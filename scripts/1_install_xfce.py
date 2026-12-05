import os
import subprocess


def run(cmd, env=None):
    print(f"[*] Executing: {cmd}")
    subprocess.run(cmd, shell=True, env=env, check=True)


def main():
    env = os.environ.copy()
    env["DEBIAN_FRONTEND"] = "noninteractive"
    rdp_pass = env.get("RDP_PASSWORD", "runner1234")
    current_user = env.get("USER", "runner")

    print("=== شروع نصب محیط دسکتاپ XFCE و XRDP ===")
    run("sudo apt-get update -y", env=env)
    run(
        "sudo apt-get install -y xfce4 xfce4-goodies dbus-x11 xorg xrdp",
        env=env,
    )

    with open(os.path.expanduser("~/.xsession"), "w", encoding="utf-8") as f:
        f.write("xfce4-session\n")

    run(f'echo "{current_user}:{rdp_pass}" | sudo chpasswd')
    run("sudo systemctl enable xrdp || true")
    run("sudo service xrdp restart || true")
    print("=== نصب XFCE با موفقیت به پایان رسید ===")


if __name__ == "__main__":
    main()
