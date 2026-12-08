"""Minimal MicroPython raw-REPL client (no mpremote/pyserial needed).

python3 tools/pyb.py exec "print(1+1)" [timeout_s]
python3 tools/pyb.py run script.py [timeout_s]      run a local file on the Pico without saving it
python3 tools/pyb.py put local_file remote_name     copy a file to the Pico
python3 tools/pyb.py get remote_name local_file     copy a file from the Pico
Set PICO_PORT to override the serial port (default: first /dev/cu.usbmodem*).
"""
import glob, os, sys, termios, time, select

PORT = os.environ.get("PICO_PORT") or (sorted(glob.glob("/dev/cu.usbmodem*")) or ["/dev/cu.usbmodem101"])[0]


class Pyb:
    def __init__(self, port=PORT):
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        a = termios.tcgetattr(self.fd)
        a[0] = 0
        a[1] = 0
        a[2] = (a[2] | termios.CS8 | termios.CREAD | termios.CLOCAL) & ~termios.PARENB & ~termios.CSTOPB
        a[3] = 0
        a[6][termios.VMIN] = 0
        a[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, a)

    def write(self, b):
        while b:
            try:
                n = os.write(self.fd, b)
                b = b[n:]
            except BlockingIOError:
                time.sleep(0.005)

    def read_until(self, end, timeout):
        buf = getattr(self, "_pending", b"")
        deadline = time.time() + timeout
        while end not in buf:
            if time.time() > deadline:
                raise TimeoutError("timeout waiting for %r, got %r" % (end, buf[-200:]))
            r, _, _ = select.select([self.fd], [], [], 0.1)
            if r:
                try:
                    chunk = os.read(self.fd, 4096)
                    buf += chunk
                    if chunk and getattr(self, "stream", False):
                        sys.stderr.write(chunk.decode(errors="replace"))
                except BlockingIOError:
                    pass
        i = buf.index(end) + len(end)
        self._pending = buf[i:]
        return buf[:i]

    def drain(self, t=0.3):
        buf = b""
        end = time.time() + t
        while time.time() < end:
            r, _, _ = select.select([self.fd], [], [], 0.05)
            if r:
                try:
                    buf += os.read(self.fd, 4096)
                except BlockingIOError:
                    pass
        return buf

    def enter_raw(self):
        self.write(b"\r\x03\x03")
        time.sleep(0.1)
        self.drain()
        self._pending = b""
        self.write(b"\r\x01")
        self.read_until(b"raw REPL; CTRL-B to exit\r\n>", 3)

    def soft_reset(self):
        # Ctrl-D on an empty raw-REPL line restarts MicroPython (without running main.py), so modules imported by an
        # earlier run are dropped and a file just written with `put` is really the one that gets imported.
        self.write(b"\x04")
        self.read_until(b"raw REPL; CTRL-B to exit\r\n>", 5)

    def exec(self, code, timeout=10):
        if isinstance(code, str):
            code = code.encode()
        for i in range(0, len(code), 256):
            self.write(code[i:i + 256])
            time.sleep(0.01)
        self.write(b"\x04")
        self.read_until(b"OK", 3)
        out = self.read_until(b"\x04", timeout)[:-1]
        err = self.read_until(b"\x04", timeout)[:-1]
        self.read_until(b">", 2)
        return out.decode(errors="replace"), err.decode(errors="replace")

    def exit_raw(self):
        self.write(b"\x02")

    def put_file(self, local, remote):
        data = open(local, "rb").read()
        self.exec("f=open(%r,'wb');w=f.write" % remote)
        for i in range(0, len(data), 256):
            o, e = self.exec("w(%r)" % data[i:i + 256])
            if e:
                raise RuntimeError(e)
        self.exec("f.close()")

    def get_file(self, remote):
        o, e = self.exec("import ubinascii;f=open(%r,'rb');print(ubinascii.hexlify(f.read()).decode());f.close()" % remote)
        if e:
            raise RuntimeError(e)
        return bytes.fromhex(o.strip())


if __name__ == "__main__":
    cmd = sys.argv[1]
    p = Pyb()
    p.enter_raw()
    if cmd in ("exec", "run"):
        p.soft_reset()
    try:
        if cmd == "exec":
            o, e = p.exec(sys.argv[2], timeout=float(sys.argv[3]) if len(sys.argv) > 3 else 10)
            sys.stdout.write(o)
            if e:
                sys.stdout.write("ERR: " + e)
        elif cmd == "run":
            o, e = p.exec(open(sys.argv[2]).read(), timeout=float(sys.argv[3]) if len(sys.argv) > 3 else 60)
            sys.stdout.write(o)
            if e:
                sys.stdout.write("ERR: " + e)
        elif cmd == "put":
            p.put_file(sys.argv[2], sys.argv[3])
            print("wrote", sys.argv[3])
        elif cmd == "get":
            open(sys.argv[3], "wb").write(p.get_file(sys.argv[2]))
            print("saved", sys.argv[3])
    finally:
        p.exit_raw()
