"""Obstacle-aware Manhattan routing on a 5-unit schematic grid."""
from collections import defaultdict
from heapq import heappop, heappush
from math import ceil, floor

STEP = 5
DIRS = ((1,0),(-1,0),(0,1),(0,-1))


def shift(p,d,n=STEP):
    return (p[0]+d[0]*n,p[1]+d[1]*n)


def distance(a,b):
    return abs(a[0]-b[0])+abs(a[1]-b[1])


def box(rect):
    a,b,c,d=rect
    return {(x,y) for x in range(ceil(a/STEP)*STEP,floor(c/STEP)*STEP+1,STEP)
                  for y in range(ceil(b/STEP)*STEP,floor(d/STEP)*STEP+1,STEP)}


def line(a,b):
    dx,dy=b[0]-a[0],b[1]-a[1]
    if dx and dy:
        raise ValueError("非正交路径")
    count=distance(a,b)//STEP
    if not count:
        return [a]
    return [shift(a,(dx//count,dy//count),i) for i in range(count+1)]


class Tree:
    def __init__(self):
        self.adj=defaultdict(set)
        self.fixed=set()

    def add(self,path):
        for a,b in zip(path,path[1:]):
            self.adj[a].add(b)
            self.adj[b].add(a)

    def segments(self):
        # Compress just the straight runs. Keep every bend, pin and branch point.
        stops=set(self.fixed)
        for p,near in self.adj.items():
            if len(near)!=2 or len({x for x,y in near})==len({y for x,y in near}):
                stops.add(p)
        result=[]
        for a in sorted(stops):
            for b in sorted(self.adj[a]):
                prev=a
                while b not in stops:
                    prev,b=b,next(iter(self.adj[b]-{prev}))
                if a<b:
                    result.append([list(a),list(b)])
        return result


class Router:
    def __init__(self,parts,rails,area):
        self.rails=rails
        self.area=area
        self.pins=[pin for part in parts for pin in part.pins if pin.net]
        self.block=set()
        self.reserved=set()
        for p in parts:
            for rect in (p.body,p.text):
                a,b,c,d=rect
                self.block |= box((a-2,b-2,c+2,d+2))
            for pin in p.pins:
                a,b,c,d=p.body
                x,y=pin.xy
                dx,dy=pin.direction
                # Include the symbol's own pin line, even for NC pins.
                end=(min(x,ceil(c/STEP)*STEP) if dx>0 else max(x,floor(a/STEP)*STEP) if dx<0 else x,
                     min(y,ceil(d/STEP)*STEP) if dy>0 else max(y,floor(b/STEP)*STEP) if dy<0 else y)
                self.block.update(line(pin.xy,end))
        for pin in self.pins:
            stem=line(pin.xy,pin.offset(10))
            if set(stem[1:]) & (self.block | self.reserved):
                raise ValueError(f"引脚出线受阻 {pin.ref}.{pin.num}")
            self.reserved.update(stem)
        self.block |= self.reserved
        self.decor=set()

    def inside(self,p):
        a,b,c,d=self.area
        return a<=p[0]<=c and b<=p[1]<=d

    def available(self,points):
        return not points & self.block and all(self.inside(p) for p in points)

    def attach(self,pin,tree):
        start=pin.offset(10)
        stem=line(pin.xy,start)
        tree.fixed.add(pin.xy)
        if tree.adj:
            target=tree.adj.keys()-self.decor
            path=self.search(start,pin.direction,target)
            if not path:
                raise ValueError(f"无法避让 {pin.ref}.{pin.num} {pin.net}")
            tree.add(path)
        tree.add(stem)
        self.block.update(tree.adj)

    def search(self,start,heading,targets):
        if not targets:
            return None
        # A bounding rectangle gives an admissible lower bound for a multi-goal search.
        xs,ys=zip(*targets)
        a,b,c,d=min(xs),min(ys),max(xs),max(ys)
        def estimate(p):
            return max(a-p[0],p[0]-c,0)+max(b-p[1],p[1]-d,0)
        queue=[(0,0,start,heading)]
        parents={(start,heading):None}
        costs={(start,heading):0}
        while queue and len(costs)<60000:
            _,cost,p,previous=heappop(queue)
            state=(p,previous)
            if cost!=costs[state]:
                continue
            if p in targets:
                path=[]
                while state:
                    path.append(state[0])
                    state=parents[state]
                return path[::-1]
            for direction in DIRS:
                q=shift(p,direction)
                if not self.inside(q) or (q in self.block and q not in targets):
                    continue
                # A turn costs five grid intervals. Avoid gratuitous zigzags.
                total=cost+STEP+(25 if direction!=previous else 0)
                if total<costs.get((q,direction),float("inf")):
                    costs[q,direction]=total
                    parents[q,direction]=(p,previous)
                    heappush(queue,(total+estimate(q),total,q,direction))
        return None

    def start_label(self,pins,tree,name):
        size=max(30,ceil(sum(9 if ord(c)>127 else 5 for c in name)/STEP)*STEP)
        # Prefer the horizontal pin of a connector over a passive bridge.
        # A shared bus label should lie on its trunk, not on an extra tail.
        for pin in sorted(pins,key=lambda p:(not p.direction[0],not p.ref.startswith(("U","H","J")))):
            start=pin.offset(10)
            for sign in ([pin.direction[0]] if pin.direction[0] else [1,-1]):
                x,y=start
                # Place the label after the last shunt tap, before the free end.
                tap=self.last_tap(pins,start) if sign==1 else x
                align=tap>x and any(q.ref==pin.ref and q.direction==(1,0) and
                    self.rails.get(q.net)=="Power" and 15<=q.xy[1]-y<=55 for q in self.pins)
                end=(tap+sign*(size+15)+(25 if align else 0),y)
                left=min(tap,end[0])+(30 if align else 5)
                text=box((left,y+1,left+size,y+9))
                run=line(start,end)
                if not self.available(set(run[1:]) | text):
                    continue
                self.attach(pin,tree)
                tree.add(run)
                self.block.update(run)
                self.block.update(text)
                # A vertical branch through the lettering would make it illegible.
                self.decor.update(pt for pt in run[1:-1] if left<=pt[0]<=left+size)
                return pin,[left,y]
        raise ValueError("无标签空间 "+name)

    def column(self,first,rest,tree):
        """Join collinear taps directly at their pin ends when the trunk is clear."""
        if not first.direction[0] or len(rest)<2 or len({p.xy[0] for p in rest})!=1:
            return
        x=rest[0].xy[0]
        start=max(tree.adj,key=lambda pt:distance(first.xy,pt))
        if (x-start[0])*first.direction[0]<0:
            return
        corner=x,start[1]
        end=max((p.xy for p in rest),key=lambda pt:distance(pt,corner))
        path=line(start,corner)+line(corner,end)[1:]
        occupied={p.xy for p in rest}
        if not occupied.issubset(path):
            return
        for pin in rest:
            if pin.direction[1]:
                if pin.offset(10) not in path:
                    return
                occupied.update(line(pin.xy,pin.offset(10)))
        if not self.available(set(path[1:])-occupied):
            return
        tree.add(path)
        tree.fixed.update(p.xy for p in rest)
        self.block.update(path)
        rest.clear()

    @staticmethod
    def last_tap(pins,start):
        x,y=start
        return max([x]+[q.xy[0] for q in pins if q.direction==(0,1) and q.ref.startswith("C")
                        and x<q.xy[0] and 10<y-q.xy[1]<=100])

    def start_flag(self,pins,tree,name,kind):
        up=1 if kind=="Power" else -1
        half=max(18,len(name)*3+6)
        if kind=="Power":
            # Reserve both the bar and the upright name before routing neighbours.
            for pin in pins:
                if pin.direction!=(1,0) or not pin.ref.startswith("U"):
                    continue
                start=pin.offset(10)
                # Align the bar with a neighbouring labelled battery branch.
                tap=self.last_tap(pins,start)
                for q in self.pins:
                    if (q.ref==pin.ref and q.direction==(1,0) and q.net not in self.rails
                            and not q.net.startswith("@") and 15<=start[1]-q.xy[1]<=55):
                        tap=max(tap,self.last_tap([p for p in self.pins if p.net==q.net],q.offset(10)))
                x,y=tap+20,start[1]
                run=line(start,(x,y))
                region=box((x,y-9,x+15+sum(10 if ord(c)>127 else 6 for c in name),y+9))
                if self.available(region|set(run[1:])):
                    self.attach(pin,tree)
                    tree.add(run)
                    self.block.update(run)
                    self.block.update(region)
                    self.decor.update(region)
                    return pin,[x,y],270
        for pin in sorted(pins,key=lambda p:-p.direction[1]*up):
            start=pin.offset(10)
            for n in (10,20,35,50,70,90):
                mid=pin.offset(n+10)
                sideways=(0,) if pin.direction[1]!=-up else (40,-40)
                for dx in sideways:
                    turn=shift(mid,(dx,0),1)
                    q=turn if pin.direction[1]==up else shift(turn,(0,up),15)
                    path=line(start,mid)+line(mid,turn)[1:]+line(turn,q)[1:]
                    x,y=q
                    region=box((x-half,min(y,y+32*up),x+half,max(y,y+32*up)))
                    if not self.available(region|set(path[1:])) or region & set(path[:-1]):
                        continue
                    self.attach(pin,tree)
                    tree.add(path)
                    self.block.update(path)
                    self.block.update(region)
                    self.decor.update(region-{q})
                    return pin,list(q),0
        raise ValueError("无电源符号空间 "+name)

    def ground_pairs(self,layout):
        """Meet a nearby return at the foot of a shunt, when both legs are clear."""
        used=set()
        for cap in self.pins:
            if (self.rails.get(cap.net)!="Ground" or cap.direction!=(0,-1)
                    or not cap.ref.startswith("C")):
                continue
            x,y=cap.xy
            candidates=[p for p in self.pins if p.net==cap.net and p.direction==(1,0)
                        and 25<=x-p.xy[0]<=140 and 15<=y-p.xy[1]<=55 and p not in used]
            for pin in sorted(candidates,key=lambda p:distance(p.xy,cap.xy)):
                v=pin.xy[1]
                q=(x,v)
                half=max(18,len(cap.net)*3+6)
                region=box((x-half,v-32,x+half,v))
                path=set(line(cap.offset(10),q)[1:]+line(pin.offset(10),q)[1:])
                if not self.available(region|path):
                    continue
                layout["routes"].append(dict(paths=[[list(p.xy),list(q)] for p in (cap,pin)]))
                layout["terminals"].append(["Ground",cap.net,list(q)])
                self.block.update(region|path)
                used.update((cap,pin))
                break
        return used

    def route(self,layout,split):
        groups=defaultdict(list)
        joined=self.ground_pairs(layout)
        for p in self.pins:
            if not self.inside(p.offset(10)):
                raise ValueError("引脚超出可用区域 "+p.ref)
            if p in joined:
                continue
            kind=self.rails.get(p.net)
            # Grounds stay local. Nearby supply pins may share one rail and flag.
            section=(p.ref,p.num) if kind=="Ground" else (p.net,p.ref) in split
            groups[p.net,section].append(p)
        ready=[]
        for (name,_),pins in groups.items():
            tree=Tree()
            entry={}
            p=pins[0]
            # A downward flag on a chip's middle left/right pin would trap
            # the pin immediately below it. Use the allowed chip ground label.
            crowded_ground = (self.rails.get(name)=="Ground" and p.ref.startswith("U") and
                 p.direction[0] and any(q.ref==p.ref and q.direction==p.direction and
                 0<p.xy[1]-q.xy[1]<40 for q in self.pins))
            if name in self.rails and not crowded_ground:
                first,at,angle=self.start_flag(pins,tree,name,self.rails[name])
                layout["terminals"].append([self.rails[name],name,at]+([angle] if angle else []))
            elif name.startswith("@"):
                first=pins[0]
                self.attach(first,tree)
            else:
                first,at=self.start_label(pins,tree,name)
                entry.update(label=name,at=at)
            rest=[p for p in pins if p!=first]
            if entry.get("label"):
                self.column(first,rest,tree)
            ready.append((tree,entry,rest))
        # Grow each tree from the nearest remaining terminal; never cross another tree.
        while any(rest for _,_,rest in ready):
            candidates=[(min(distance(p.offset(10),q) for q in tree.adj),i,j)
                        for i,(tree,_,rest) in enumerate(ready) for j,p in enumerate(rest)]
            _,i,j=min(candidates)
            tree,_,rest=ready[i]
            self.attach(rest.pop(j),tree)
        for tree,entry,_ in ready:
            entry["paths"]=tree.segments()
            layout["routes"].append(entry)
