"""My own cycle-by-cycle model, separate from Wokwi: runs the PIO words found in
main.c, feeds an ideal 595, and measures the 8 row outputs. Usage: model.py main.c"""
import re,sys
src=open(sys.argv[1]).read()
code=[int(x,16) for x in re.findall(r'^\s+0x([0-9a-f]{4}), //',src,re.M)]
if len(code)!=14: sys.exit(f'expected 14 PIO words in main.c, found {len(code)}')
F=40e6
def run(words,stretch):
    prog=code[:]; prog[1]|=stretch<<8
    pc=0;x=0;osr=0;delay=0;ser=0;side=0;fifo=list(words);sr=0;q=0;out=[];idle=0
    psrclk=prclk=0
    while idle<200:
        stalled=False
        if delay: delay-=1
        else:
            i=prog[pc];op=i>>13;side=(i>>11)&3;d=(i>>8)&7;nxt=(pc+1)%len(prog)
            if op==0:
                assert (i>>5)&7==2
                if x: nxt=i&31
                x=(x-1)&0xffffffff
            elif op==3:
                assert (i>>5)&7==0 and i&31==1
                ser=osr>>31; osr=(osr<<1)&0xffffffff
            elif op==4:
                assert i&0xff==0xa0
                if fifo: osr=fifo.pop(0)
                else: stalled=True
            elif op==5:
                if (i>>5)&7==0: ser=1 if (i>>3)&3==1 else 0; assert i&7==3
                else: assert i&0xff==0x42
            elif op==7: assert (i>>5)&7==1; x=i&31
            if stalled: idle+=1
            else: pc=nxt; delay=d
        srclk,rclk=side&1,side>>1
        # RCLK copies the shift register as it was before this edge
        if rclk and not prclk: q=sr
        if srclk and not psrclk: sr=((sr<<1)|ser)&0xff
        psrclk,prclk=srclk,rclk
        out.append(q)
    return out
def measure(out):
    res={k:set() for k in('T0H','T1H','T0L','T1L')};bits=[]
    for r in range(8):
        b=[];e=0;was=0;one=0
        for i,v in enumerate(out):
            n=v>>r&1
            if n==was: continue
            t=round((i-e)/F*1e9)
            if n:
                if b: res['T1L' if one else 'T0L'].add(t)
            else:
                one=t>625; b.append(int(one)); res['T1H' if one else 'T0H'].add(t)
            e=i;was=n
        bits.append(b)
    return res,bits
if __name__=='__main__':
    import random
    random.seed(1); data=[random.randrange(256) for _ in range(8*24)]
    for F,s in((38.4e6,0),(40e6,0),(40e6,4)):
        res,bits=measure(run([d<<24 for d in data],s))
        ok=all(bits[r]==[d>>r&1 for d in data] for r in range(8))
        print(f'{F/1e6} MHz stretch',s,{k:sorted(v) for k,v in res.items()},'all 8 rows decode' if ok else 'ROWS WRONG')
