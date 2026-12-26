import json, os, subprocess as sp, time, hashlib, math, tempfile
from pathlib import Path
os.sched_setaffinity(0,{min(os.sched_getaffinity(0))})
git=lambda *a:sp.check_output(['git','-C','upstream',*a])
rev='4dc334c86d43f83371b194ca91618ed99e0e49ca'
refs=[git('rev-parse',rev+'^').decode().strip(),rev]
root='src/packaging'
files=git('ls-tree','-r','--name-only',rev,root).decode().splitlines()
changed=git('diff','--name-only',*refs,'--',root).decode().splitlines()
data=[{f:git('show',r+':'+f) for f in files} for r in refs]
def write(i,all_files=False):
    for f in files if all_files else changed:
        p=Path(f)
        p.parent.mkdir(exist_ok=True,parents=True)
        p.write_bytes(data[i][f])
        os.utime(p,(1700000000+i,)*2)
def run(*cmd):
    t=time.perf_counter_ns()
    r=sp.run(cmd,capture_output=True,text=True,timeout=60)
    ms=(time.perf_counter_ns()-t)/1e6
    return [r.returncode,r.stdout,r.stderr],ms
flags=['--show-column-numbers','--no-error-summary','--python-version','3.12']
m='.venv/bin/mypy'
d='.venv/bin/dmypy'
out=dict(refs=refs,changed=changed,cpu=list(os.sched_getaffinity(0)),binary=hashlib.sha256(Path('check').read_bytes()).hexdigest(),oracle=[],blood=[],samples={})
for i in [0,1]:
    write(i,True)
    assert sorted(str(p) for p in Path(root).rglob('*.py'))==sorted(f for f in files if f.endswith('.py'))
    r,_=run(m,*flags,'--no-incremental','--cache-dir=/dev/null',root)
    print(r[1].count(': error:'),flush=True)
    assert r[0]==1 and not r[2] and r[1].count(': error:')==[5,1][i],r
    out['oracle'].append(r)
    probes={f:run('./check','--cli',f)[0] for f in files if f.endswith('.py')}
    probes['all']=run('./check','--cli',*probes)[0]
    out['blood'].append(probes)
    print([k for k,v in probes.items() if v[0]!=3])
def normalize(r):
    groups={}
    for line in r[1].splitlines(keepends=True):
        groups.setdefault(line.split(":")[0],[]).append(line)
    return r[0],groups,r[2]
def check(cmd,i,key):
    r,ms=run(*cmd)
    assert normalize(r)==normalize(out['oracle'][i]),(cmd,r)
    out['samples'].setdefault(key,[]).append(ms)
with tempfile.TemporaryDirectory() as cache:
    cli=[m,*flags,'--cache-dir',cache,root]
    daemon=[d,'check',root]
    write(0)
    check(cli,0,'cli_prime')
    assert run(d,'start','--',*flags,'--cache-dir',cache+'/dm')[0][0]==0
    try:
        check(daemon,0,'daemon_prime')
        for n in range(30):
            for i,phase in [(1,'edit'),(0,'revert')]:
                write(i)
                for name,cmd in [('cli',cli),('daemon',daemon)][::1-2*(n%2)]:
                    check(cmd,i,name+'_'+phase)
    finally:
        run(d,'stop')
for k,v in out['samples'].items():
    print(k,len(v),*[sorted(v)[math.ceil(len(v)*p)-1] for p in [.5,.95]])
Path('evidence/repeat.json').write_text(json.dumps(out,indent=2))
