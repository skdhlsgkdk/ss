import os
import subprocess


def run(cmd, env=None):
    print(f"[*] Executing: {cmd}")
    subprocess.run(cmd, shell=True, env=env, check=True)


def main():
    env = os.environ.copy()
    env["DEBIAN_FRONTEND"] = "noninteractive"
    rdp_user = env.get("RDP_USERNAME", "milad").strip() or "milad"
    rdp_pass = env.get("RDP_PASSWORD", "runner1234")
    workspace = env.get("GITHUB_WORKSPACE", os.getcwd())

    print("=== شروع نصب محیط دسکتاپ XFCE و XRDP ===")
    run("sudo apt-get update -y", env=env)
    run(
        "sudo apt-get install -y xfce4 xfce4-goodies dbus-x11 xorg xrdp",
        env=env,
    )

    # ساخت استاندارد کاربر milad و اعطای دسترسی کامل sudo
    run(f'id -u {rdp_user} >/dev/null 2>&1 || sudo adduser --disabled-password --gecos "" {rdp_user}')
    run(f"sudo usermod -aG sudo,adm,audio,video,plugdev,netdev {rdp_user}")
    run(f'echo "{rdp_user}:{rdp_pass}" | sudo chpasswd')
    run(f'echo "{rdp_user} ALL=(ALL) NOPASSWD:ALL" | sudo tee /etc/sudoers.d/{rdp_user} >/dev/null')
    run(f"sudo chmod 0440 /etc/sudoers.d/{rdp_user}")

    # فعال‌سازی نشست کاربری systemd و سوکت D-Bus برای کاربر جدید
    uid = subprocess.check_output(f"id -u {rdp_user}", shell=True, text=True).strip()
    run(f"sudo loginctl enable-linger {rdp_user} || true")
    run(f"sudo systemctl start user@{uid}.service || true")

    # اسکریپت اجرای مستقیم XFCE با D-Bus پایدار
    session_launcher = (
        "#!/bin/sh\n"
        "export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\n"
        "export XDG_CONFIG_DIRS=/etc/xdg\n"
        "export XDG_DATA_DIRS=/usr/local/share:/usr/share\n"
        "export XDG_SESSION_TYPE=x11\n"
        "export XDG_CURRENT_DESKTOP=XFCE\n"
        "\n"
        "UID_NUM=$(id -u)\n"
        'if [ -S "/run/user/$UID_NUM/bus" ]; then\n'
        '    export XDG_RUNTIME_DIR="/run/user/$UID_NUM"\n'
        '    export DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$UID_NUM/bus"\n'
        "else\n"
        "    unset XDG_RUNTIME_DIR\n"
        "    DBUS_ADDR=$(dbus-daemon --session --fork --print-address)\n"
        '    export DBUS_SESSION_BUS_ADDRESS="$DBUS_ADDR"\n'
        "fi\n"
        "\n"
        "exec xfce4-session\n"
    )

    user_home = f"/home/{rdp_user}"
    with open("/tmp/xfce_session_launcher.sh", "w", encoding="utf-8") as f:
        f.write(session_launcher)

    run(f"sudo cp /tmp/xfce_session_launcher.sh {user_home}/.xsession")
    run(f"sudo chmod +x {user_home}/.xsession")
    run(f"sudo chown {rdp_user}:{rdp_user} {user_home}/.xsession")

    run("sudo cp /tmp/xfce_session_launcher.sh /etc/xrdp/startwm.sh")
    run("sudo chmod +x /etc/xrdp/startwm.sh")

    # دادن دسترسی کامل پوشه ریپازیتوری به کاربر milad و ساخت میانبر ~/project
    run("sudo chmod a+x /home/runner /home/runner/work 2>/dev/null || true")
    if os.path.exists(workspace):
        run(f"sudo chown -R {rdp_user}:{rdp_user} {workspace}")
        run(f"sudo ln -sfn {workspace} {user_home}/project")
        run(f"sudo chown -h {rdp_user}:{rdp_user} {user_home}/project")

    run("sudo systemctl enable xrdp || true")
    run("sudo service xrdp restart || true")
    print(f"=== نصب XFCE و تنظیم کاربر {rdp_user} با موفقیت انجام شد ===")


if __name__ == "__main__":
    main()
