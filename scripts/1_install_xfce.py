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

    # ساخت کاربر milad با گروه‌های دسکتاپ و دسترسی sudo بدون رمز
    run(f'id -u {rdp_user} >/dev/null 2>&1 || sudo adduser --disabled-password --gecos "" {rdp_user}')
    run(f"sudo usermod -aG sudo,adm,audio,video,plugdev,netdev {rdp_user}")
    run(f'echo "{rdp_user}:{rdp_pass}" | sudo chpasswd')
    run(f'echo "{rdp_user} ALL=(ALL) NOPASSWD:ALL" | sudo tee /etc/sudoers.d/{rdp_user} >/dev/null')
    run(f"sudo chmod 0440 /etc/sudoers.d/{rdp_user}")

    user_home = f"/home/{rdp_user}"
    run(f"sudo mkdir -p {user_home}/.config {user_home}/.cache")
    run(f"sudo rm -f {user_home}/.xsession")

    # اسکریپت راه‌اندازی اختصاصی XFCE با باس D-Bus مستقل و اجرای مستقیم xfconfd
    startwm_content = """#!/bin/sh
exec > "$HOME/.xsession-errors" 2>&1

if test -r /etc/profile; then
    . /etc/profile
fi
if test -r "$HOME/.profile"; then
    . "$HOME/.profile"
fi

unset DBUS_SESSION_BUS_ADDRESS
unset DBUS_SESSION_BUS_PID
unset SESSION_MANAGER

UID_NUM=$(id -u)
if [ -d "/run/user/$UID_NUM" ] && [ -w "/run/user/$UID_NUM" ]; then
    export XDG_RUNTIME_DIR="/run/user/$UID_NUM"
else
    export XDG_RUNTIME_DIR="/tmp/runtime-$USER"
    mkdir -p "$XDG_RUNTIME_DIR"
    chmod 700 "$XDG_RUNTIME_DIR"
fi

export XDG_CONFIG_DIRS="/etc/xdg"
export XDG_DATA_DIRS="/usr/local/share:/usr/share"
export XDG_CONFIG_HOME="$HOME/.config"
export XDG_CACHE_HOME="$HOME/.cache"
export XDG_CURRENT_DESKTOP="XFCE"
export XDG_SESSION_DESKTOP="xfce"
export XDG_SESSION_TYPE="x11"

mkdir -p "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME"

DBUS_ADDR=$(dbus-daemon --session --fork --print-address)
export DBUS_SESSION_BUS_ADDRESS="$DBUS_ADDR"

XFCONFD_BIN=$(find /usr/lib -name xfconfd 2>/dev/null | head -n 1)
if [ -n "$XFCONFD_BIN" ] && [ -x "$XFCONFD_BIN" ]; then
    "$XFCONFD_BIN" &
    sleep 1
fi

exec /usr/bin/startxfce4
"""

    with open("/tmp/startwm.sh", "w", encoding="utf-8") as f:
        f.write(startwm_content)

    run("sudo cp /tmp/startwm.sh /etc/xrdp/startwm.sh")
    run("sudo chmod +x /etc/xrdp/startwm.sh")

    run(f"sudo cp /tmp/startwm.sh {user_home}/startwm.sh")
    run(f"sudo chmod +x {user_home}/startwm.sh")
    run(f"sudo chown -R {rdp_user}:{rdp_user} {user_home}")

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
