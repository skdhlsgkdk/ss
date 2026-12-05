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

    run("sudo service dbus start || true")

    # ساخت کاربر milad و اعطای دسترسی sudo بدون رمز
    run(f"id -u {rdp_user} >/dev/null 2>&1 || sudo useradd -m -s /bin/bash -G sudo {rdp_user}")
    run(f'echo "{rdp_user}:{rdp_pass}" | sudo chpasswd')
    run(f'echo "{rdp_user} ALL=(ALL) NOPASSWD:ALL" | sudo tee /etc/sudoers.d/{rdp_user} >/dev/null')
    run(f"sudo chmod 0440 /etc/sudoers.d/{rdp_user}")

    user_home = f"/home/{rdp_user}"
    session_script = (
        "#!/bin/sh\n"
        "unset DBUS_SESSION_BUS_ADDRESS\n"
        "unset XDG_RUNTIME_DIR\n"
        "export XDG_CONFIG_DIRS=/etc/xdg:/etc/xdg/xfce4\n"
        "export XDG_DATA_DIRS=/usr/share:/usr/local/share\n"
        "exec dbus-run-session -- startxfce4\n"
    )
    with open("/tmp/user_xsession", "w", encoding="utf-8") as f:
        f.write(session_script)

    run(f"sudo cp /tmp/user_xsession {user_home}/.xsession")
    run(f"sudo chmod +x {user_home}/.xsession")
    run(f"sudo chown {rdp_user}:{rdp_user} {user_home}/.xsession")

    # تنظیم startwm.sh برای پشتیبانی کامل XRDP از نشست D-Bus
    run("sudo cp /tmp/user_xsession /etc/xrdp/startwm.sh")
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
