"""Re-create every case from scratch: data -> figures -> trace-back -> literature checks.

    python run_cases.py                 # needs numpy + matplotlib
    python run_cases.py --keep-data     # do not regenerate the synthetic raw data

Uses the plugin's own command line (../dsh-plugin-paper-figures/python/figtool.py), the same code
the DSH tools call. Each case folder is used as the "workspace": data/ and specs/ in, figures/ out.
"""
import argparse
import glob
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FIGTOOL = os.path.join(HERE, "..", "dsh-plugin-paper-figures", "python", "figtool.py")


def figtool(*args, cwd):
    r = subprocess.run([sys.executable, FIGTOOL, *args, "--workspace", cwd], capture_output=True, text=True)
    return json.loads(r.stdout.strip().splitlines()[-1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep-data", action="store_true")
    a = ap.parse_args()
    if not a.keep_data:
        subprocess.run([sys.executable, os.path.join(HERE, "make_case_data.py")], check=True)
    ok = True
    for case in sorted(glob.glob(os.path.join(HERE, "0*"))):
        for spec in sorted(glob.glob(os.path.join(case, "specs", "*.json"))):
            r = figtool("render", os.path.relpath(spec, case), cwd=case)
            print(f"{os.path.basename(case)}: render {r.get('figure')} -> {r.get('status')} {r.get('check')}")
            for i in r.get("issues", []):
                print("    ", i)
            ok &= r.get("status") == "exported"
            t = figtool("trace", r.get("figure", ""), cwd=case)
            print(f"{os.path.basename(case)}: trace  {t.get('figure')} -> {t.get('status')} ({t.get('summary')})")
            ok &= t.get("status") == "pass"
    v = subprocess.run([sys.executable, os.path.join(HERE, "verify_cases.py")])
    ok &= v.returncode == 0
    print("\nALL CASES OK" if ok else "\nSOME CHECKS FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
