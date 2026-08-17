import os
import subprocess
import time
import socket

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
PG_DIR = os.path.join(BACKEND_DIR, "pgsql")
DATA_DIR = os.path.join(PG_DIR, "data")
BIN_DIR = os.path.join(PG_DIR, "package", "native", "bin")
PID_FILE = os.path.join(DATA_DIR, "postmaster.pid")

def is_port_open(host="127.0.0.1", port=5432):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        return s.connect_ex((host, port)) == 0

def start_postgres():
    if is_port_open():
        print("PostgreSQL is already running on port 5432!")
        return

    if os.path.exists(PID_FILE):
        print(f"Removing stale pid file: {PID_FILE}")
        try:
            os.remove(PID_FILE)
        except Exception as e:
            print(f"Failed to remove pid file: {e}")

    pg_ctl = os.path.join(BIN_DIR, "pg_ctl.exe")
    logfile = os.path.join(PG_DIR, "postgres.log")
    cmd = [pg_ctl, "-D", DATA_DIR, "-l", logfile, "start"]
    print("Starting PostgreSQL server...")
    res = subprocess.run(cmd, capture_output=True, text=True)
    print("stdout:", res.stdout)
    print("stderr:", res.stderr)

    for _ in range(10):
        if is_port_open():
            print("PostgreSQL started successfully on port 5432!")
            return
        time.sleep(0.5)
    print("Warning: PostgreSQL port 5432 not open after 5 seconds.")

if __name__ == "__main__":
    start_postgres()
