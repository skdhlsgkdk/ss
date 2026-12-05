import os
import subprocess


def main():
    deb_path = "/tmp/google-chrome-stable_current_amd64.deb"

    print("=== دانلود و نصب آخرین نسخه Google Chrome ===")
    subprocess.run(
        f"wget -q -O {deb_path} https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb",
        shell=True,
        check=True,
    )
    subprocess.run("sudo apt-get update -y", shell=True, check=True)
    subprocess.run(f"sudo apt-get install -y {deb_path}", shell=True, check=True)

    if os.path.exists(deb_path):
        os.remove(deb_path)

    subprocess.run("google-chrome --version", shell=True, check=True)
    print("=== نصب Google Chrome کامل شد ===")


if __name__ == "__main__":
    main()
