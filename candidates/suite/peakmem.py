"""peakmem.py COMMAND...: the most memory that processes and files in memory need while COMMAND runs, above the level before; from /proc/meminfo, every 10 ms"""
import subprocess,sys,time
def now(): d=dict(l.split(':') for l in open('/proc/meminfo')); return sum(int(d[k].split()[0]) for k in ('AnonPages','Shmem','PageTables'))/2**20
a=min(now() for _ in range(5)); m=0; p=subprocess.Popen(sys.argv[1:])
while p.poll() is None: m=max(m,now()); time.sleep(.01)
print(f'peak {m-a:.2f} GB above the start, afterwards {now()-a:+.2f} GB, exit {p.returncode}')
