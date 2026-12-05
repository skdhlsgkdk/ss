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

    # آماده‌سازی پوشه‌های تنظیمات کاربر با مالکیت صحیح برای xfconfd
    user_home = f"/home/{rdp_user}"
    run(f"sudo mkdir -p {user_home}/.config {user_home}/.cache")
    with open("/tmp/user_xsession", "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\nexport XDG_CONFIG_DIRS=/etc/xdg\nexec xfce4-session\n")
    run(f"sudo cp /tmp/user_xsession {user_home}/.xsession")
    run(f"sudo chmod +x {user_home}/.xsession")
    run(f"sudo chown -R {rdp_user}:{rdp_user} {user_home}")

    # حذف اجباری سوکت ناقص pam_systemd تا Xsession یک D-Bus سالم با dbus-launch بسازد
    startwm_content = (
        "#!/bin/sh\n"
        "if test -r /etc/profile; then\n"
        "    . /etc/profile\n"
        "fi\n"
        "if test -r ~/.profile; then\n"
        "    . ~/.profile\n"
        "fi\n"
        "unset DBUS_SESSION_BUS_ADDRESS\n"
        "unset XDG_RUNTIME_DIR\n"
        "export XDG_CONFIG_DIRS=/etc/xdg\n"
        "export XDG_DATA_DIRS=/usr/local/share:/usr/share\n"
        "test -x /etc/X11/Xsession && exec /etc/X11/Xsession\n"
        "exec /bin/sh /etc/X11/Xsession\n"
    )
    with open("/tmp/startwm.sh", "w", encoding="utf-8") as f:
        f.write(startwm_content)
    run("sudo cp /tmp/startwm.sh /etc/xrdp/startwm.sh")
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
