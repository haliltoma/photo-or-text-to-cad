import os, sys
MAGIC = {b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xfe\xed\xfa\xcf"}
n = 0; size = 0; allf = 0
for r, _, fs in os.walk(sys.argv[1]):
    for f in fs:
        p = os.path.join(r, f)
        if os.path.islink(p): continue
        allf += 1
        try:
            with open(p, "rb") as fh:
                if fh.read(4) in MAGIC: n += 1; size += os.path.getsize(p)
        except OSError: pass
print(f"files={allf} macho={n} macho_MB={size/1e6:.0f}")
