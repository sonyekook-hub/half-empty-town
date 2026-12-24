"""Prepare a published network file. Two changes, nothing else.

1. The Kentucky files measure tank levels from the ground, so EPANET would count
   7 to 44 m of water that is not there. The water sits in the band between the lowest
   and the highest level: in 17 of the 21 tanks that band holds 0.2, 0.25, 0.5 or
   1 million gallons, the usual sizes, within 2%. Each tank is lifted by 90% of its
   lowest level, and all levels, also those in pump controls, are lowered by the same
   amount. Hydraulic heads do not change.
2. A pump timetable written as "AT TIME 1, 15, 25, 39 ..." ends after its last entry.
   It is written once with the hour of the day, so that it repeats every day (Net3).

Usage: python make_networks.py source.inp target.inp
"""
import re, sys


def band(text):
    out, shift, sec = [], {}, ""
    si = bool(re.search(r"^\s*UNITS\s+(LPS|LPM|MLD|CMH|CMD)\b", text, re.I | re.M))
    limit = 0.3 if si else 1.0
    for pas in (1, 2):
        out, sec = [], ""
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("["):
                sec = s.upper()
            elif s and not s.startswith(";"):
                w = s.split(";")[0].split()
                if sec.startswith("[TANKS") and len(w) >= 6:
                    lo = float(w[3])
                    z = 0.9 * lo if lo > limit and not (len(w) > 7 and w[7]) else 0.0
                    if z:
                        shift[w[0]] = z
                        area = 3.141592653589793 / 4 * float(w[5]) ** 2
                        line = " %s\t%.6f\t%.6f\t%.6f\t%.6f\t%s\t%.6f" % (
                            w[0], float(w[1]) + z, float(w[2]) - z, lo - z, float(w[4]) - z, w[5], area * (lo - z))
                if pas == 2 and sec.startswith("[CONTROLS"):
                    m = re.match(r"^(.*\bNODE\s+)(\S+)(\s+(?:ABOVE|BELOW)\s+)(\S+)(.*)$", line, re.I)
                    if m and m.group(2) in shift:
                        line = m.group(1) + m.group(2) + m.group(3) + "%.6f" % (float(m.group(4)) - shift[m.group(2)]) + m.group(5)
            out.append(line)
    return "\n".join(out) + "\n"


def daily(text):
    pat = re.compile(r"^\s*LINK\s+(\S+)\s+(\S+)\s+AT\s+TIME\s+(\d+)\s*$", re.I)
    seen, out = set(), []
    for line in text.splitlines():
        m = pat.match(line)
        if m:
            key = (m.group(1), m.group(2).upper(), int(m.group(3)) % 24)
            if key in seen:
                continue
            seen.add(key)
            line = "Link %s %s AT CLOCKTIME %d:00" % key
        out.append(line)
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    src, dst = sys.argv[1:3]
    with open(src, encoding="latin-1") as f:
        t = daily(band(f.read()))
    with open(dst, "w", encoding="latin-1") as f:
        f.write(t)
