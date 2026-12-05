import base64
import csv
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request

HISTORY_FILE = os.path.abspath("used_vpngate_servers.json")
VPNGATE_API = "http://www.vpngate.net/api/iphone/"
CONNECT_TIMEOUT = 30
NETNS_NAME = "vpnns"

COUNTRY_LANG_MAP = {
    "JP": "ja-JP,ja;q=0.9,en-US;q=0.8",
    "KR": "ko-KR,ko;q=0.9,en-US;q=0.8",
    "US": "en-US,en;q=0.9",
    "GB": "en-GB,en;q=0.9",
    "DE": "de-DE,de;q=0.9,en;q=0.8",
    "FR": "fr-FR,fr;q=0.9,en;q=0.8",
    "NL": "nl-NL,nl;q=0.9,en;q=0.8",
    "CA": "en-CA,en;q=0.9,fr-CA;q=0.8",
    "AU": "en-AU,en;q=0.9",
    "RU": "ru-RU,ru;q=0.9,en;q=0.8",
    "BR": "pt-BR,pt;q=0.9,en;q=0.8",
    "IN": "en-IN,en;q=0.9,hi;q=0.8",
    "TR": "tr-TR,tr;q=0.9,en;q=0.8",
    "TH": "th-TH,th;q=0.9,en;q=0.8",
    "VN": "vi-VN,vi;q=0.9,en;q=0.8",
    "ID": "id-ID,id;q=0.9,en;q=0.8",
    "SG": "en-SG,en;q=0.9",
    "HK": "zh-HK,zh;q=0.9,en;q=0.8",
    "TW": "zh-TW,zh;q=0.9,en;q=0.8",
}


def ensure_dependencies():
    pkgs = []
    if shutil.which("openvpn") is None:
        pkgs.append("openvpn")
    if shutil.which("curl") is None:
        pkgs.append("curl")
    if pkgs:
        subprocess.run(
            f"sudo apt-get update -y && sudo apt-get install -y {' '.join(pkgs)} tzdata iproute2",
            shell=True,
            check=True,
        )
    if not os.path.exists("/dev/net/tun"):
        os.makedirs("/dev/net", exist_ok=True)
        subprocess.run("sudo mknod /dev/net/tun c 10 200 && sudo chmod 600 /dev/net/tun", shell=True, check=False)


def setup_isolated_netns(dns_list=None):
    cleanup_netns()
    if not dns_list:
        dns_list = ["1.1.1.1", "8.8.8.8"]

    os.makedirs(f"/etc/netns/{NETNS_NAME}", exist_ok=True)
    subprocess.run(f"sudo mkdir -p /etc/netns/{NETNS_NAME}", shell=True, check=True)
    dns_content = "\n".join([f"nameserver {d}" for d in dns_list]) + "\n"
    with open("/tmp/vpnns_resolv.conf", "w", encoding="utf-8") as f:
        f.write(dns_content)
    subprocess.run(f"sudo cp /tmp/vpnns_resolv.conf /etc/netns/{NETNS_NAME}/resolv.conf", shell=True, check=True)

    subprocess.run(f"sudo ip netns add {NETNS_NAME}", shell=True, check=True)
    subprocess.run(f"sudo ip netns exec {NETNS_NAME} ip link set lo up", shell=True, check=True)

    # ایجاد پل ارتباطی veth برای دسترسی OpenVPN داخل netns به اینترنت میزبان
    subprocess.run("sudo ip link add veth_host type veth peer name veth_vpn", shell=True, check=True)
    subprocess.run(f"sudo ip link set veth_vpn netns {NETNS_NAME}", shell=True, check=True)
    subprocess.run("sudo ip addr add 10.200.200.1/24 dev veth_host", shell=True, check=True)
    subprocess.run("sudo ip link set veth_host up", shell=True, check=True)

    subprocess.run(f"sudo ip netns exec {NETNS_NAME} ip addr add 10.200.200.2/24 dev veth_vpn", shell=True, check=True)
    subprocess.run(f"sudo ip netns exec {NETNS_NAME} ip link set veth_vpn up", shell=True, check=True)
    subprocess.run(f"sudo ip netns exec {NETNS_NAME} ip route add default via 10.200.200.1", shell=True, check=True)

    subprocess.run("sudo sysctl -w net.ipv4.ip_forward=1 >/dev/null", shell=True, check=True)
    subprocess.run(
        "sudo iptables -t nat -C POSTROUTING -s 10.200.200.0/24 -j MASQUERADE 2>/dev/null || "
        "sudo iptables -t nat -A POSTROUTING -s 10.200.200.0/24 -j MASQUERADE",
        shell=True,
        check=True,
    )


def cleanup_netns():
    subprocess.run("sudo pkill -9 openvpn 2>/dev/null || true", shell=True, check=False)
    subprocess.run(f"sudo ip netns del {NETNS_NAME} 2>/dev/null || true", shell=True, check=False)
    subprocess.run("sudo ip link del veth_host 2>/dev/null || true", shell=True, check=False)


def update_netns_dns(dns_list):
    if not dns_list:
        dns_list = ["1.1.1.1", "8.8.8.8"]
    dns_content = "\n".join([f"nameserver {d}" for d in dns_list]) + "\n"
    with open("/tmp/vpnns_resolv.conf", "w", encoding="utf-8") as f:
        f.write(dns_content)
    subprocess.run(f"sudo cp /tmp/vpnns_resolv.conf /etc/netns/{NETNS_NAME}/resolv.conf", shell=True, check=True)


def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {"used_ips": []}


def save_history(history):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)


def get_ip_info(use_netns=False):
    apis = [
        "http://ip-api.com/json/?fields=status,country,countryCode,timezone,query",
        "https://ipapi.co/json/",
    ]
    prefix = ["sudo", "ip", "netns", "exec", NETNS_NAME] if use_netns else []
    for url in apis:
        try:
            out = subprocess.check_output(
                prefix + ["curl", "-s", "--max-time", "10", url],
                text=True,
            )
            data = json.loads(out)
            if "query" in data and data.get("status") == "success":
                return {
                    "ip": data["query"],
                    "country": data.get("country", "Unknown"),
                    "country_code": data.get("countryCode", "US"),
                    "timezone": data.get("timezone", "UTC"),
                }
            if "ip" in data and "timezone" in data:
                return {
                    "ip": data["ip"],
                    "country": data.get("country_name", "Unknown"),
                    "country_code": data.get("country_code", "US"),
                    "timezone": data.get("timezone", "UTC"),
                }
        except Exception:
            continue
    return None


def fetch_vpngate_servers():
    print("[*] دریافت لیست جدید سرورهای VPNGate...")
    req = urllib.request.Request(VPNGATE_API, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw_text = resp.read().decode("utf-8", errors="ignore")

    lines = [line for line in raw_text.splitlines() if not line.startswith("*")]
    if not lines:
        return []
    if lines[0].startswith("#"):
        lines[0] = lines[0][1:]

    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    servers = []
    for row in reader:
        ip = (row.get("IP") or "").strip()
        b64_cfg = (row.get("OpenVPN_ConfigData_Base64") or "").strip()
        if not ip or not b64_cfg:
            continue
        try:
            ovpn_text = base64.b64decode(b64_cfg).decode("utf-8", errors="ignore")
            score = int(row.get("Score") or 0)
            servers.append({
                "ip": ip,
                "country": row.get("CountryLong", ""),
                "country_code": row.get("CountryShort", ""),
                "score": score,
                "ovpn": ovpn_text,
            })
        except Exception:
            continue

    servers.sort(key=lambda x: x["score"], reverse=True)
    return servers


def set_system_timezone(tz_name):
    print(f"[*] تنظیم ساعت و منطقه زمانی روی: {tz_name}")
    subprocess.run(f"sudo timedatectl set-timezone {tz_name} 2>/dev/null || true", shell=True, check=False)
    zone_path = f"/usr/share/zoneinfo/{tz_name}"
    if os.path.exists(zone_path):
        subprocess.run(f"sudo ln -sf {zone_path} /etc/localtime", shell=True, check=False)


def build_android_spoof_extension(base_dir, lang_tag):
    ext_dir = os.path.join(base_dir, "android_spoof_ext")
    os.makedirs(ext_dir, exist_ok=True)

    manifest = {
        "manifest_version": 3,
        "name": "Android Env Helper",
        "version": "1.0",
        "content_scripts": [
            {
                "matches": ["<all_urls>"],
                "js": ["spoof.js"],
                "run_at": "document_start",
                "all_frames": True,
                "world": "MAIN",
            }
        ],
    }
    with open(os.path.join(ext_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f)

    primary_lang = lang_tag.split(",")[0]
    spoof_js = f"""
    (() => {{
        const defineProp = (obj, prop, val) => {{
            try {{
                Object.defineProperty(obj, prop, {{ get: () => val, configurable: true }});
            }} catch (e) {{}}
        }};
        defineProp(navigator, 'platform', 'Linux armv8l');
        defineProp(navigator, 'maxTouchPoints', 5);
        defineProp(navigator, 'language', '{primary_lang}');
        defineProp(navigator, 'languages', ['{primary_lang}', 'en-US']);
        defineProp(navigator, 'userAgentData', {{
            brands: [
                {{ brand: 'Chromium', version: '131' }},
                {{ brand: 'Google Chrome', version: '131' }},
                {{ brand: 'Not_A Brand', version: '24' }}
            ],
            mobile: true,
            platform: 'Android',
            getHighEntropyValues: async () => ({{
                architecture: 'arm',
                bitness: '64',
                brands: [
                    {{ brand: 'Chromium', version: '131' }},
                    {{ brand: 'Google Chrome', version: '131' }},
                    {{ brand: 'Not_A Brand', version: '24' }}
                ],
                fullVersionList: [
                    {{ brand: 'Chromium', version: '131.0.6778.135' }},
                    {{ brand: 'Google Chrome', version: '131.0.6778.135' }}
                ],
                mobile: true,
                model: 'SM-S918B',
                platform: 'Android',
                platformVersion: '14.0.0',
                uaFullVersion: '131.0.6778.135'
            }})
        }});
        defineProp(screen, 'width', 412);
        defineProp(screen, 'height', 915);
        defineProp(screen, 'availWidth', 412);
        defineProp(screen, 'availHeight', 915);
        defineProp(screen, 'colorDepth', 24);
        defineProp(screen, 'pixelDepth', 24);
    }})();
    """
    with open(os.path.join(ext_dir, "spoof.js"), "w", encoding="utf-8") as f:
        f.write(spoof_js)

    return ext_dir


def wipe_all_chrome_traces(temp_dir):
    print("[*] پاک‌سازی کامل تمام کوکی‌ها، کش و ردپاهای مرورگر...")
    subprocess.run("pkill -9 -f google-chrome 2>/dev/null || true", shell=True, check=False)
    time.sleep(0.5)
    shutil.rmtree(temp_dir, ignore_errors=True)
    for path in [
        os.path.expanduser("~/.config/google-chrome"),
        os.path.expanduser("~/.cache/google-chrome"),
    ]:
        shutil.rmtree(path, ignore_errors=True)
    print("[+] مرورگر کاملاً خام شد.")


def connect_openvpn_in_netns(ovpn_content, timeout_sec=30):
    ovpn_file = "/tmp/active_vpngate.ovpn"
    with open(ovpn_file, "w", encoding="utf-8") as f:
        f.write(ovpn_content)

    cmd = [
        "sudo", "ip", "netns", "exec", NETNS_NAME,
        "openvpn",
        "--config", ovpn_file,
        "--data-ciphers", "AES-256-GCM:AES-128-GCM:CHACHA20-POLY1305:AES-128-CBC",
        "--connect-retry-max", "1",
        "--verb", "3",
    ]
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    pushed_dns = []
    start_time = time.monotonic()
    connected = False
    os.set_blocking(proc.stdout.fileno(), False)

    while time.monotonic() - start_time < timeout_sec:
        if proc.poll() is not None:
            break
        try:
            line = proc.stdout.readline()
        except Exception:
            line = ""

        if line:
            dns_matches = re.findall(r"dhcp-option DNS (\d+\.\d+\.\d+\.\d+)", line)
            for d in dns_matches:
                if d not in pushed_dns:
                    pushed_dns.append(d)
            if "Initialization Sequence Completed" in line:
                connected = True
                break
        else:
            time.sleep(0.2)

    if not connected:
        subprocess.run("sudo pkill -9 openvpn 2>/dev/null || true", shell=True, check=False)
        return None, []

    return proc, pushed_dns


def launch_android_chrome_and_wait(timezone_str, country_code):
    temp_profile = tempfile.mkdtemp(prefix="chrome_android_fresh_")
    lang_header = COUNTRY_LANG_MAP.get(country_code.upper(), "en-US,en;q=0.9")
    primary_lang = lang_header.split(",")[0]
    ext_dir = build_android_spoof_extension(temp_profile, lang_header)

    android_ua = (
        "Mozilla/5.0 (Linux; Android 14; SM-S918B) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Mobile Safari/537.36"
    )

    current_user = os.environ.get("USER", "runner")
    display = os.environ.get("DISPLAY", ":10.0")

    chrome_cmd = [
        "sudo", "ip", "netns", "exec", NETNS_NAME,
        "sudo", "-u", current_user,
        "env",
        f"DISPLAY={display}",
        f"TZ={timezone_str}",
        f"LANG={primary_lang.replace('-', '_')}.UTF-8",
        "google-chrome",
        f"--user-data-dir={temp_profile}",
        f"--load-extension={ext_dir}",
        f"--user-agent={android_ua}",
        f"--lang={primary_lang}",
        "--window-size=412,915",
        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-sync",
        "--disable-features=Translate",
        "--no-sandbox",
        "https://whoer.net",
    ]

    print("[*] اجرای Google Chrome در حالت اندروید (پنجره را ببندید تا پاک‌سازی و تغییر سرور انجام شود)...")
    try:
        browser_proc = subprocess.Popen(chrome_cmd)
        browser_proc.wait()
    finally:
        wipe_all_chrome_traces(temp_profile)


def main():
    ensure_dependencies()
    orig_info = get_ip_info(use_netns=False)
    orig_ip = orig_info["ip"] if orig_info else ""
    print(f"[*] IP اصلی سرور گیت‌هاب: {orig_ip}")

    try:
        while True:
            history = load_history()
            used_set = set(history.get("used_ips", []))

            try:
                servers = fetch_vpngate_servers()
            except Exception as e:
                print(f"[!] خطا در دریافت لیست VPNGate: {e} — تلاش مجدد تا ۵ ثانیه...")
                time.sleep(5)
                continue

            fresh_servers = [s for s in servers if s["ip"] not in used_set]
            if not fresh_servers:
                print("[!] تمام سرورهای فعلی استفاده شده‌اند. در حال دریافت مجدد...")
                time.sleep(10)
                continue

            connected_any = False
            for srv in fresh_servers:
                ip = srv["ip"]
                history["used_ips"].append(ip)
                save_history(history)

                print(f"\n[*] تلاش برای اتصال به {ip} ({srv['country']}) — مهلت ۳۰ ثانیه...")
                setup_isolated_netns()
                vpn_proc, pushed_dns = connect_openvpn_in_netns(srv["ovpn"], CONNECT_TIMEOUT)

                if not vpn_proc:
                    print(f"[-] اتصال به {ip} در ۳۰ ثانیه برقرار نشد. رفتن به سرور بعدی...")
                    cleanup_netns()
                    continue

                update_netns_dns(pushed_dns)
                time.sleep(2)

                new_info = get_ip_info(use_netns=True)
                if not new_info or new_info["ip"] == orig_ip:
                    print(f"[-] تانل متصل شد اما IP تغییر نکرد ({ip}). رفتن به سرور بعدی...")
                    cleanup_netns()
                    continue

                print(f"[+] اتصال موفق! IP: {new_info['ip']} | کشور: {new_info['country']} | ساعت: {new_info['timezone']}")
                set_system_timezone(new_info["timezone"])

                launch_android_chrome_and_wait(new_info["timezone"], new_info["country_code"])

                cleanup_netns()
                connected_any = True
                break

            if not connected_any:
                time.sleep(3)

    except KeyboardInterrupt:
        print("\n[!] توقف اسکریپت توسط کاربر.")
    finally:
        cleanup_netns()


if __name__ == "__main__":
    main()
