from pathlib import Path
from getpass import getpass
import sys
def main():
    if not sys.stdin.isatty():
        raise SystemExit("Open in a local terminal.")
    p=Path(__file__).resolve().parents[1]/".env"
    if p.exists():
        raise SystemExit("Local .env already exists. Nothing changed.")
    key=getpass("Paste your personal DeepSeek API key (input hidden), then press Enter: ").strip()
    if not key.startswith("sk-") or len(key)<20 or not all(c.isascii() and (c.isalnum() or c in "-_") for c in key):
        raise SystemExit("Invalid format. Nothing saved.")
    with p.open("x",encoding="utf-8") as f:
        f.write("DEEPSEEK_API_KEY="+key+"\n")
    print("Saved to local .env only. No requests made. Do not share that file.")
if __name__=="__main__":
    main()
