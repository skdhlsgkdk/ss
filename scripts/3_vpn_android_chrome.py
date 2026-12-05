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
import urllib.error
import urllib.request

CF_ACCOUNT_ID = "9f710cc84c5dc13348557e9547e1153f"
CF_NAMESPACE_ID = "f117b3acb7964b60b81eb4e0f2a38521"
CF_KV_KEY = "used_ips"
LOCAL_FALLBACK_FILE = "/tmp/used_vpngate_fallback.json"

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


def get_cf_token():
    token = os.environ.get("CF_API_TOKEN", "").strip()
    if not token and os.path.exists("/etc/environment"):
        try:
            with open("/etc/environment", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("CF_API_TOKEN="):
                        token = line.split("=", 1)[1].strip().strip('"').strip("'")
                        break
        except Exception:
            pass
    return token


def load_local_fallback():
    if os.path.exists(LOCAL_FALLBACK_FILE):
        try:
            with open(LOCAL_FALLBACK_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get("used_ips"), list):
                    return data["used_ips"]
        except Exception:
            pass
    return []


def save_local_fallback(ips):
    try:
        with open(LOCAL_FALLBACK_FILE, "w", encoding="utf-8") as f:
            json.dump({"used_ips": list(dict.fromkeys(ips))}, f)
    except Exception:
        pass


def load_history():
    local_ips = load_local_fallback()
    token = get_cf_token()
    if not token:
        print("[!] هشدار: توکن CF_API_TOKEN یافت نشد (استفاده از حافظه موقت تا زمان تنظیم توکن).")
        return {"used_ips": local_ips}

    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}"
        f"/storage/kv/namespaces/{CF_NAMESPACE_ID}/values/{CF_KV_KEY}"
    )
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, dict) and isinstance(data.get("used_ips"), list):
                merged = list(dict.fromkeys(data["used_ips"] + local_ips))
                save_local_fallback(merged)
                return {"used_ips": merged}
    except urllib.error.HTTPError as e:
        if e.code != 404:
            print(f"[!] خطا در خواندن حافظه کلودفلر ({e.code})")
    except Exception as e:
        print(f"[!] خطای شبکه هنگام خواندن از کلودفلر: {e}")

    return {"used_ips": local_ips}


def save_history(history):
    merged_ips = list(dict.fromkeys(load_local_fallback() + history.get("used_ips", [])))
    save_local_fallback(merged_ips)
    history["used_ips"] = merged_ips

    token = get_cf_token()
    if not token:
        return

    remote = load_history()
    merged_ips = list(dict.fromkeys(remote.get("used_ips", []) + merged_ips))
    history["used_ips"] = merged_ips
    save_local_fallback(merged_ips)

    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}"
        f"/storage/kv/namespaces/{CF_NAMESPACE_ID}/values/{CF_KV_KEY}"
    )
    payload = json.dumps(history, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="PUT",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status == 200:
                print(f"[*] حافظه کلودفلر به‌روزرسانی شد (کل IPهای ثبت‌شده: {len(merged_ips)}).")
    except Exception as e:
        print(f"[!] خطا در ذخیره حافظه در کلودفلر: {e}")


def ensure_dependencies():
    pkgs = []
    if shutil.which("openvpn") is None:
        pkgs.append("openvpn")
    if shutil.which("curl") is None:
        pkgs.append("curl")
    if not os.path.exists("/usr/share/fonts/truetype/roboto"):
        pkgs.append("fonts-roboto")
    if not os.path.exists("/usr/share/fonts/opentype/noto"):
        pkgs.append("fonts-noto-cjk")
    if pkgs:
        subprocess.run(
            f"sudo apt-get update -y && sudo apt-get install -y {' '.join(pkgs)} tzdata iproute2",
            shell=True,
            check=True,
        )
    if not os.path.exists("/dev/net/tun"):
        subprocess.run(
            "sudo mkdir -p /dev/net && sudo mknod /dev/net/tun c 10 200 && sudo chmod 600 /dev/net/tun",
            shell=True,
            check=False,
        )


def get_real_chrome_version():
    try:
        out = subprocess.check_output(["google-chrome", "--version"], text=True).strip()
        m = re.search(r"(\d+)\.(\d+\.\d+\.\d+)", out)
        if m:
            return m.group(1), f"{m.group(1)}.{m.group(2)}"
    except Exception:
        pass
    return "158", "158.0.0.0"


def detect_active_display(username):
    env_disp = os.environ.get("DISPLAY", "").strip()
    if env_disp:
        return env_disp
    try:
        out = subprocess.check_output(["ps", "-u", username, "-o", "args="], text=True)
        m = re.search(r"Xorg\s+(:\d+)", out)
        if m:
            return m.group(1)
    except Exception:
        pass
    return ":10.0"


def setup_isolated_netns():
    cleanup_netns()
    subprocess.run(f"sudo mkdir -p /etc/netns/{NETNS_NAME}", shell=True, check=True)
    with open("/tmp/vpnns_resolv.conf", "w", encoding="utf-8") as f:
        f.write("nameserver 1.1.1.1\nnameserver 8.8.8.8\n")
    subprocess.run(f"sudo cp /tmp/vpnns_resolv.conf /etc/netns/{NETNS_NAME}/resolv.conf", shell=True, check=True)

    subprocess.run(f"sudo ip netns add {NETNS_NAME}", shell=True, check=True)
    subprocess.run(f"sudo ip netns exec {NETNS_NAME} ip link set lo up", shell=True, check=True)

    subprocess.run("sudo ip link add veth_host type veth peer name veth_vpn", shell=True, check=True)
    subprocess.run(f"sudo ip link set veth_vpn netns {NETNS_NAME}", shell=True, check=True)
    subprocess.run("sudo ip addr add 10.200.200.1/24 dev veth_host", shell=True, check=True)
    subprocess.run("sudo ip link set veth_host up", shell=True, check=True)

    subprocess.run(f"sudo ip netns exec {NETNS_NAME} ip addr add 10.200.200.2/24 dev veth_vpn", shell=True, check=True)
    subprocess.run(f"sudo ip netns exec {NETNS_NAME} ip link set veth_vpn up", shell=True, check=True)
    subprocess.run(f"sudo ip netns exec {NETNS_NAME} ip route add default via 10.200.200.1", shell=True, check=True)

    subprocess.run("sudo sysctl -w net.ipv4.ip_forward=1 >/dev/null", shell=True, check=True)
    subprocess.run(
        "sudo iptables -C FORWARD -i veth_host -j ACCEPT 2>/dev/null || sudo iptables -I FORWARD 1 -i veth_host -j ACCEPT",
        shell=True,
        check=True,
    )
    subprocess.run(
        "sudo iptables -C FORWARD -o veth_host -j ACCEPT 2>/dev/null || sudo iptables -I FORWARD 1 -o veth_host -j ACCEPT",
        shell=True,
        check=True,
    )
    subprocess.run(
        "sudo iptables -t nat -C POSTROUTING -s 10.200.200.0/24 -j MASQUERADE 2>/dev/null || "
        "sudo iptables -t nat -A POSTROUTING -s 10.200.200.0/24 -j MASQUERADE",
        shell=True,
        check=True,
    )


def enable_strict_vpn_killswitch(vpn_server_ip, dns_list):
    if not dns_list:
        dns_list = ["1.1.1.1"]
    with open("/tmp/vpnns_resolv.conf", "w", encoding="utf-8") as f:
        for d in dns_list:
            f.write(f"nameserver {d}\n")
    subprocess.run(f"sudo cp /tmp/vpnns_resolv.conf /etc/netns/{NETNS_NAME}/resolv.conf", shell=True, check=True)

    cmds = [
        f"sudo ip netns exec {NETNS_NAME} iptables -P OUTPUT DROP",
        f"sudo ip netns exec {NETNS_NAME} iptables -A OUTPUT -o lo -j ACCEPT",
        f"sudo ip netns exec {NETNS_NAME} iptables -A OUTPUT -o tun0 -j ACCEPT",
        f"sudo ip netns exec {NETNS_NAME} iptables -A OUTPUT -o veth_vpn -d {vpn_server_ip} -j ACCEPT",
        f"sudo ip netns exec {NETNS_NAME} iptables -t mangle -A POSTROUTING -o tun0 -p tcp --tcp-flags SYN,RST SYN -j TCPMSS --clamp-mss-to-pmtu",
    ]
    for c in cmds:
        subprocess.run(c, shell=True, check=False)


def cleanup_netns():
    subprocess.run("sudo pkill -9 openvpn 2>/dev/null || true", shell=True, check=False)
    subprocess.run(f"sudo ip netns del {NETNS_NAME} 2>/dev/null || true", shell=True, check=False)
    subprocess.run("sudo ip link del veth_host 2>/dev/null || true", shell=True, check=False)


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
            is_tcp = "proto tcp" in ovpn_text.lower()
            servers.append({
                "ip": ip,
                "country": row.get("CountryLong", ""),
                "country_code": row.get("CountryShort", ""),
                "score": score,
                "is_tcp": is_tcp,
                "ovpn": ovpn_text,
            })
        except Exception:
            continue

    servers.sort(key=lambda x: (x["is_tcp"], x["score"]), reverse=True)

    buckets = {}
    for s in servers:
        prefix = ".".join(s["ip"].split(".")[:2])
        buckets.setdefault(prefix, []).append(s)

    diversified = []
    while buckets:
        for prefix in list(buckets.keys()):
            diversified.append(buckets[prefix].pop(0))
            if not buckets[prefix]:
                del buckets[prefix]

    return diversified


def is_tun_connected():
    res = subprocess.run(
        ["sudo", "ip", "netns", "exec", NETNS_NAME, "ip", "-4", "addr", "show", "tun0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    return "inet " in res.stdout


def connect_openvpn_blind_wait(ovpn_content, timeout_sec=30):
    ovpn_file = "/tmp/active_vpngate.ovpn"
    log_file = "/tmp/active_vpngate.log"
    with open(ovpn_file, "w", encoding="utf-8") as f:
        f.write(ovpn_content)
    subprocess.run(["sudo", "rm", "-f", log_file], check=False)

    cmd = [
        "sudo", "ip", "netns", "exec", NETNS_NAME,
        "openvpn",
        "--config", ovpn_file,
        "--log", log_file,
        "--data-ciphers", "AES-256-GCM:AES-128-GCM:CHACHA20-POLY1305:AES-128-CBC",
        "--tls-cert-profile", "insecure",
        "--connect-retry", "2", "5",
        "--resolv-retry", "infinite",
    ]
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    start_time = time.monotonic()
    while time.monotonic() - start_time < timeout_sec:
        if is_tun_connected():
            pushed_dns = []
            if os.path.exists(log_file):
                try:
                    with open(log_file, "r", encoding="utf-8", errors="ignore") as lf:
                        log_txt = lf.read()
                    for d in re.findall(r"dhcp-option DNS (\d+\.\d+\.\d+\.\d+)", log_txt):
                        if d not in pushed_dns:
                            pushed_dns.append(d)
                except Exception:
                    pass
            return proc, pushed_dns
        time.sleep(1)

    subprocess.run("sudo pkill -9 openvpn 2>/dev/null || true", shell=True, check=False)
    return None, []


def set_system_timezone(tz_name):
    print(f"[*] تنظیم ساعت و منطقه زمانی روی: {tz_name}")
    subprocess.run(f"sudo timedatectl set-timezone {tz_name} 2>/dev/null || true", shell=True, check=False)
    zone_path = f"/usr/share/zoneinfo/{tz_name}"
    if os.path.exists(zone_path):
        subprocess.run(f"sudo ln -sf {zone_path} /etc/localtime", shell=True, check=False)


def start_persistent_android_cdp_daemon(timezone_str, lang_header, android_ua, major_ver, full_ver):
    cdp_daemon = r"""
import base64
import json
import os
import socket
import time
import urllib.request

tz = os.environ["CDP_TZ"]
lang_header = os.environ["CDP_LANG"]
ua = os.environ["CDP_UA"]
major_ver = os.environ["CDP_MAJOR"]
full_ver = os.environ["CDP_FULL"]

browser_ws = None
for _ in range(60):
    try:
        with urllib.request.urlopen("http://127.0.0.1:9222/json/version", timeout=1) as r:
            info = json.loads(r.read().decode("utf-8"))
        if "webSocketDebuggerUrl" in info:
            browser_ws = info["webSocketDebuggerUrl"]
            break
    except Exception:
        time.sleep(0.2)

if not browser_ws:
    raise SystemExit(1)

ws_path = browser_ws.split("127.0.0.1:9222", 1)[1]
sock = socket.create_connection(("127.0.0.1", 9222), timeout=10)
sock.settimeout(None)
key = base64.b64encode(os.urandom(16)).decode("ascii")
handshake = (
    f"GET {ws_path} HTTP/1.1\r\n"
    f"Host: 127.0.0.1:9222\r\n"
    f"Upgrade: websocket\r\n"
    f"Connection: Upgrade\r\n"
    f"Sec-WebSocket-Key: {key}\r\n"
    f"Sec-WebSocket-Version: 13\r\n\r\n"
).encode("ascii")
sock.sendall(handshake)

buf = b""
while b"\r\n\r\n" not in buf:
    chunk = sock.recv(1024)
    if not chunk:
        raise SystemExit(1)
    buf += chunk

cmd_counter = 0
def send_cdp(method, params=None, session_id=None):
    global cmd_counter
    cmd_counter += 1
    payload = {"id": cmd_counter, "method": method}
    if params is not None:
        payload["params"] = params
    if session_id is not None:
        payload["sessionId"] = session_id
    raw = json.dumps(payload).encode("utf-8")
    mask = os.urandom(4)
    n = len(raw)
    if n < 126:
        hdr = bytes([0x81, 0x80 | n])
    elif n < 65536:
        hdr = bytes([0x81, 0x80 | 126]) + n.to_bytes(2, "big")
    else:
        hdr = bytes([0x81, 0x80 | 127]) + n.to_bytes(8, "big")
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(raw))
    sock.sendall(hdr + mask + masked)

def recv_exact(n):
    out = b""
    while len(out) < n:
        c = sock.recv(n - len(out))
        if not c:
            return None
        out += c
    return out

def recv_cdp():
    while True:
        hdr = recv_exact(2)
        if not hdr:
            return None
        opcode = hdr[0] & 0x0F
        masked = (hdr[1] & 0x80) != 0
        n = hdr[1] & 0x7F
        if n == 126:
            ext = recv_exact(2)
            if not ext:
                return None
            n = int.from_bytes(ext, "big")
        elif n == 127:
            ext = recv_exact(8)
            if not ext:
                return None
            n = int.from_bytes(ext, "big")
        mask_key = recv_exact(4) if masked else b""
        data = recv_exact(n)
        if data is None:
            return None
        if masked:
            data = bytes(b ^ mask_key[i % 4] for i, b in enumerate(data))
        if opcode == 8:
            return None
        if opcode == 9:
            sock.sendall(bytes([0x8A, 0x80]) + os.urandom(4))
            continue
        if opcode == 1:
            return json.loads(data.decode("utf-8", errors="ignore"))

brands = [
    {"brand": "Chromium", "version": major_ver},
    {"brand": "Google Chrome", "version": major_ver},
    {"brand": "Not;A=Brand", "version": "24"},
]
full_version_list = [
    {"brand": "Chromium", "version": full_ver},
    {"brand": "Google Chrome", "version": full_ver},
    {"brand": "Not;A=Brand", "version": "24.0.0.0"},
]

hardware_script = '''
(() => {
    const def = (proto, prop, val) => {
        try { Object.defineProperty(proto, prop, { get: () => val, configurable: true }); } catch (e) {}
    };
    def(Navigator.prototype, 'hardwareConcurrency', 8);
    def(Navigator.prototype, 'deviceMemory', 8);
    def(Navigator.prototype, 'webdriver', false);
    const patchGL = (ctx) => {
        if (!ctx || !ctx.prototype) return;
        const orig = ctx.prototype.getParameter;
        ctx.prototype.getParameter = function(p) {
            if (p === 37445) return 'Qualcomm';
            if (p === 37446) return 'Adreno (TM) 740';
            return orig.apply(this, arguments);
        };
    };
    patchGL(window.WebGLRenderingContext);
    patchGL(window.WebGL2RenderingContext);
})();
'''

def apply_android_to_session(session_id, target_type, should_navigate=False):
    send_cdp("Emulation.setUserAgentOverride", {
        "userAgent": ua,
        "acceptLanguage": lang_header,
        "platform": "Linux armv8l",
        "userAgentMetadata": {
            "brands": brands,
            "fullVersionList": full_version_list,
            "fullVersion": full_ver,
            "platform": "Android",
            "platformVersion": "14.0.0",
            "architecture": "arm",
            "model": "SM-S918B",
            "mobile": True,
            "bitness": "64",
            "wow64": False
        }
    }, session_id=session_id)

    if target_type in ("page", "iframe"):
        send_cdp("Emulation.setDeviceMetricsOverride", {
            "width": 412,
            "height": 640,
            "deviceScaleFactor": 2.625,
            "mobile": True,
            "screenWidth": 412,
            "screenHeight": 800,
            "screenOrientation": {"type": "portraitPrimary", "angle": 0}
        }, session_id=session_id)
        send_cdp("Emulation.setTouchEmulationEnabled", {
            "enabled": True,
            "maxTouchPoints": 5
        }, session_id=session_id)
        send_cdp("Emulation.setTimezoneOverride", {
            "timezoneId": tz
        }, session_id=session_id)
        send_cdp("Page.addScriptToEvaluateOnNewDocument", {
            "source": hardware_script
        }, session_id=session_id)

    if should_navigate:
        send_cdp("Page.navigate", {"url": "https://whoer.net"}, session_id=session_id)

    send_cdp("Runtime.runIfWaitingForDebugger", {}, session_id=session_id)

send_cdp("Target.setAutoAttach", {
    "autoAttach": True,
    "waitForDebuggerOnStart": True,
    "flatten": True
})

navigated_first_page = False
while True:
    msg = recv_cdp()
    if msg is None:
        break
    if msg.get("method") == "Target.attachedToTarget":
        params = msg.get("params", {})
        sid = params.get("sessionId")
        tinfo = params.get("targetInfo", {})
        ttype = tinfo.get("type", "")
        if sid:
            do_nav = False
            if ttype == "page" and not navigated_first_page:
                navigated_first_page = True
                do_nav = True
            apply_android_to_session(sid, ttype, should_navigate=do_nav)
"""
    env_args = [
        f"CDP_TZ={timezone_str}",
        f"CDP_LANG={lang_header}",
        f"CDP_UA={android_ua}",
        f"CDP_MAJOR={major_ver}",
        f"CDP_FULL={full_ver}",
    ]
    return subprocess.Popen(
        ["sudo", "ip", "netns", "exec", NETNS_NAME, "env"] + env_args + ["python3", "-c", cdp_daemon],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def wipe_all_chrome_traces(temp_dir):
    print("[*] پاک‌سازی کامل تمام کوکی‌ها، کش و ردپاهای مرورگر...")
    subprocess.run("pkill -9 -f google-chrome 2>/dev/null || true", shell=True, check=False)
    time.sleep(0.5)
    shutil.rmtree(temp_dir, ignore_errors=True)
    for path in [
        os.path.expanduser("~/.config/google-chrome"),
        os.path.expanduser("~/.cache/google-chrome"),
        os.path.expanduser("~/.pki"),
    ]:
        shutil.rmtree(path, ignore_errors=True)
    print("[+] مرورگر کاملاً خام شد.")


def launch_android_chrome_and_wait(timezone_str, country_code):
    temp_profile = tempfile.mkdtemp(prefix="chrome_android_fresh_")
    lang_header = COUNTRY_LANG_MAP.get(country_code.upper(), "en-US,en;q=0.9")
    primary_lang = lang_header.split(",")[0]
    major_ver, full_ver = get_real_chrome_version()

    android_ua = (
        f"Mozilla/5.0 (Linux; Android 14; SM-S918B) "
        f"AppleWebKit/537.36 (KHTML, like Gecko) "
        f"Chrome/{major_ver}.0.0.0 Mobile Safari/537.36"
    )

    current_user = os.environ.get("USER", "milad")
    user_home = os.path.expanduser(f"~{current_user}")
    display = detect_active_display(current_user)
    xauth = os.environ.get("XAUTHORITY", f"{user_home}/.Xauthority")
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR", f"/tmp/runtime-{current_user}")
    os.makedirs(runtime_dir, exist_ok=True)
    chrome_err_log = os.path.join(user_home, ".chrome_launch.log")

    chrome_cmd = [
        "sudo", "ip", "netns", "exec", NETNS_NAME,
        "sudo", "-H", "-u", current_user,
        "env",
        f"HOME={user_home}",
        f"USER={current_user}",
        f"LOGNAME={current_user}",
        f"DISPLAY={display}",
        f"XAUTHORITY={xauth}",
        f"XDG_RUNTIME_DIR={runtime_dir}",
        f"TZ={timezone_str}",
        f"LANG={primary_lang.replace('-', '_')}.UTF-8",
        "google-chrome",
        f"--user-data-dir={temp_profile}",
        "--remote-debugging-port=9222",
        "--remote-debugging-address=127.0.0.1",
        "--remote-allow-origins=*",
        f"--user-agent={android_ua}",
        f"--lang={primary_lang}",
        "--window-size=430,740",
        "--touch-events=enabled",
        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        "--use-gl=angle",
        "--use-angle=swiftshader",
        "--enable-webgl",
        "--ignore-gpu-blocklist",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-sync",
        "--disable-features=Translate",
        "about:blank",
    ]

    print(f"[*] اجرای Google Chrome {full_ver} در حالت اندروید بومی دائمی بدون نشت...")
    cdp_proc = None
    start_ts = time.monotonic()
    try:
        with open(chrome_err_log, "w", encoding="utf-8") as err_fp:
            browser_proc = subprocess.Popen(
                chrome_cmd,
                stdout=subprocess.DEVNULL,
                stderr=err_fp,
            )
            cdp_proc = start_persistent_android_cdp_daemon(timezone_str, lang_header, android_ua, major_ver, full_ver)
            browser_proc.wait()
        if time.monotonic() - start_ts < 3 and os.path.exists(chrome_err_log):
            with open(chrome_err_log, "r", encoding="utf-8", errors="ignore") as f:
                err_txt = f.read().strip()
            if err_txt:
                print(f"[!] پیام توقف زودهنگام کروم:\n{err_txt[:400]}")
    finally:
        if cdp_proc and cdp_proc.poll() is None:
            cdp_proc.terminate()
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
            print(f"[*] تعداد سرورهای استفاده‌شده در حافظه کلودفلر: {len(used_set)}")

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

                proto_label = "TCP" if srv["is_tcp"] else "UDP"
                print(f"\n[*] تلاش آزادانه برای اتصال به {ip} ({srv['country']} - {proto_label}) — مهلت ۳۰ ثانیه...")
                setup_isolated_netns()
                vpn_proc, pushed_dns = connect_openvpn_blind_wait(srv["ovpn"], CONNECT_TIMEOUT)

                if not vpn_proc:
                    print(f"[-] اتصال به {ip} در ۳۰ ثانیه برقرار نشد. رفتن به سرور بعدی...")
                    cleanup_netns()
                    continue

                enable_strict_vpn_killswitch(ip, pushed_dns)
                time.sleep(2)

                new_info = get_ip_info(use_netns=True)
                if not new_info or new_info["ip"] == orig_ip:
                    print(f"[-] تانل ساخته شد اما اینترنت عبور نکرد ({ip}). رفتن به سرور بعدی...")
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
