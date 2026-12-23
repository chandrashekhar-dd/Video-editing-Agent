import subprocess
import sys


def main() -> None:
    subprocess.run([sys.executable, "prep.py"], check=True)
    subprocess.run([sys.executable, "render.py"], check=True)


if __name__ == "__main__":
    main()
