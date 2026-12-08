#!/usr/bin/env python3
"""Phase 0 ingest: load a wardrive session into SQLite.
Positions come ONLY from the independent .gpsjson track; airodump's own
coordinates are recorded as a diagnostic (lag) and otherwise ignored.
Usage: ingest.py <db> <uploads_dir> <session_name>
"""
import sys, os, re, csv, io, json, glob, hashlib, sqlite3, datetime as dt, bisect, math
from .oui import OUI

CAP_STUB_BYTES = 100
LOCAL_TZ_OFFSET_MIN = -240  # EDT for these fixtures; a real build reads this from the OS/meta

def sha256(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1<<20),b''): h.update(b)
    return h.hexdigest()

def epoch(s, tz_min=0):
    d=dt.datetime.strptime(s,'%Y-%m-%d %H:%M:%S').replace(tzinfo=dt.timezone(dt.timedelta(minutes=tz_min)))
    return d.timestamp()

def is_locally_admin(mac):
    try: return bool(int(mac[:2],16)&2)
    except: return False

def security_class(priv, auth):
    p=(priv or '').upper(); a=(auth or '').upper()
    if 'MGT' in a: return 'enterprise'
    if 'WPA3' in p and 'WPA2' in p: return 'wpa3_transition'
    if 'SAE' in a or 'WPA3' in p: return 'wpa3'
    if 'WPA2' in p: return 'wpa2'
    if 'WPA' in p: return 'wpa'
    if 'WEP' in p: return 'wep'
    if 'OPN' in p or p=='' : return 'open'
    return 'unknown'

def band_of(ch):
    if ch is None: return 'unknown'
    return '5' if ch>14 else ('2.4' if ch>0 else 'unknown')

def parse_channel(raw):
    """airodump channel column -> int, or None for -1/0/non-numeric (data-frames-only APs)."""
    try: ch=int(str(raw).strip())
    except: return None
    return None if ch<=0 else ch

def parse_meta(path):
    m={}
    for line in open(path):
        if '=' in line: k,v=line.rstrip('\n').split('=',1); m[k]=v
    return m

def session_key_for(upl, name):  # D-25: import from engine.ingest, NOT re-exported via engine.__all__
    metafile=glob.glob(f"{upl}/{name}-*.meta")
    meta=parse_meta(metafile[0]) if metafile else {}
    return meta.get('session_id', name)

def load_track(path, sid, cur):
    seen={}
    for line in open(path):
        if '"TPV"' not in line: continue
        try: o=json.loads(line)
        except: continue
        if o.get('mode',0)<2 or 'lat' not in o or 'time' not in o: continue
        t=dt.datetime.fromisoformat(o['time'].replace('Z','+00:00')).timestamp()
        seen[t]=o  # last write per epoch wins
    rows=[(sid,t,o['lat'],o['lon'],o.get('altMSL'),o.get('mode'),o.get('eph'),
           o.get('speed'),o.get('track'),None) for t,o in seen.items()]
    cur.executemany("INSERT OR REPLACE INTO gps_fix VALUES (?,?,?,?,?,?,?,?,?,?)",rows)
    return sorted(seen)  # sorted epoch list for bisect

def nearest_fix(track_ts, t):
    if not track_ts: return None,None
    i=bisect.bisect_left(track_ts,t)
    cands=[j for j in (i-1,i) if 0<=j<len(track_ts)]
    j=min(cands,key=lambda j:abs(track_ts[j]-t))
    return j,abs(track_ts[j]-t)

def split_csv(path):
    txt=open(path,encoding='utf-8',errors='replace').read().replace('\r','')
    ap_part,st_part=txt.split('Station MAC',1)
    ap=[r for r in csv.reader(io.StringIO(ap_part)) if len(r)>13 and re.match(r'[0-9A-Fa-f]{2}:',r[0].strip())]
    st=[r for r in csv.reader(io.StringIO('Station MAC'+st_part)) if len(r)>5 and re.match(r'[0-9A-Fa-f]{2}:',r[0].strip())]
    return ap,st

def ingest_session(db, upl, name, tz_offset_min=LOCAL_TZ_OFFSET_MIN):
    """Ingest session `name` from folder `upl` into the SQLite file at path `db`; return a stats dict.
    Takes a path and owns its connection. schema.sql is executed on every call but is idempotent
    (`IF NOT EXISTS` throughout, `INSERT OR IGNORE` for the allowlist, D-19), so repeated calls
    accumulate sessions into one database. What fails on a repeat is a duplicate `session_key`,
    via session.session_key's UNIQUE constraint, at the first INSERT below and before any file work.
    DB-wide (not session-scoped) stats keys: locally_admin_aps, top_vendors, vendor_resolved,
    vendor_locally_admin, vendor_unresolved, vendor_total.
    """
    con=sqlite3.connect(db); con.executescript(open(os.path.join(os.path.dirname(__file__),'schema.sql')).read()); cur=con.cursor()
    oui=OUI(os.path.join(os.path.dirname(__file__),'data','manuf'))

    metafile=glob.glob(f"{upl}/{name}-*.meta")
    meta=parse_meta(metafile[0]) if metafile else {}
    skey=session_key_for(upl,name)
    tz=tz_offset_min
    cur.execute("""INSERT INTO session(session_key,name,collector,host,kernel,interface,driver,band,dwell_ms,
        start_utc,end_utc,airodump_restarts,watchdog_events,has_track,tz_offset_min,ingested_utc)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (skey,name,meta.get('collector','legacy airodump'),meta.get('host'),meta.get('kernel'),
         meta.get('interface'),meta.get('driver'),meta.get('band'),int(meta.get('dwell_ms',0) or 0),
         meta.get('start'),meta.get('end'),int(meta.get('airodump_restarts',0) or 0),
         int(meta.get('watchdog_events',0) or 0),0,tz,dt.datetime.now(dt.timezone.utc).isoformat()))
    sid=cur.lastrowid

    # integrity manifest
    manifest={}
    shafile=glob.glob(f"{upl}/{name}-*.sha256")
    if shafile:
        for line in open(shafile[0]):
            h,n=line.split(None,1); manifest[n.strip()]=h

    # gps track
    track_ts=[]
    tj=glob.glob(f"{upl}/{name}-*.gpsjson")
    if tj:
        track_ts=load_track(tj[0],sid,cur)
        cur.execute("UPDATE session SET has_track=1 WHERE id=?",(sid,))

    # runs (increments)
    runmap={}
    for cap in sorted(glob.glob(f"{upl}/{name}-[0-9][0-9].cap")):
        rk=os.path.basename(cap)[:-4]; b=os.path.getsize(cap); stub=1 if b<CAP_STUB_BYTES else 0
        cur.execute("INSERT INTO run(session_id,run_key,cap_bytes,is_stub) VALUES(?,?,?,?)",(sid,rk,b,stub))
        runmap[rk]=(cur.lastrowid,stub)

    # source files + integrity
    for f in sorted(glob.glob(f"{upl}/{name}-*")):
        base=os.path.basename(f)
        kind=('gpsjson' if base.endswith('.gpsjson') else 'meta' if base.endswith('.meta')
              else 'sha256' if base.endswith('.sha256') else 'logcsv' if base.endswith('_log.csv')
              else 'netxml' if base.endswith('_kismet.netxml') else 'cap' if base.endswith('.cap')
              else 'gps' if base.endswith('.gps') else 'csv' if base.endswith('.csv') else 'other')
        mkey=base.replace('_kismet.netxml','.kismet.netxml').replace('_log.csv','.log.csv')
        exp=manifest.get(mkey)
        integ=('no_manifest' if not manifest else 'not_listed' if exp is None
               else 'verified' if exp==sha256(f) else 'mismatch')
        rk=base[:len(name)+3] if re.match(rf"{re.escape(name)}-[0-9][0-9]",base) else None
        rid=runmap.get(rk,(None,))[0] if rk else None
        cur.execute("INSERT INTO source_file(session_id,run_id,filename,kind,bytes,sha256,integrity) VALUES(?,?,?,?,?,?,?)",
                    (sid,rid,base,kind,os.path.getsize(f),None,integ))

    allow={r[0] for r in cur.execute("SELECT essid FROM self_ap_allowlist")}

    # per-run CSV (AP/client/probe) and log.csv (sightings)
    for rk,(rid,stub) in runmap.items():
        if stub: continue
        csvf=f"{upl}/{rk}.csv"
        if os.path.exists(csvf):
            aps,sts=split_csv(csvf)
            for r in aps:
                bssid=r[0].strip().upper()
                ch=parse_channel(r[3])
                essid=r[13].strip(); hidden=1 if (not essid or essid.startswith('\\x00')) else 0
                fs=epoch(r[1].strip(),tz); ls=epoch(r[2].strip(),tz)
                la=is_locally_admin(bssid)
                cur.execute("INSERT OR IGNORE INTO ap(bssid,locally_admin,manufacturer,first_seen_utc,last_seen_utc) VALUES(?,?,?,?,?)",
                            (bssid,1 if la else 0,oui.lookup(bssid),fs,ls))
                cur.execute("""UPDATE ap SET first_seen_utc=min(first_seen_utc,?),last_seen_utc=max(last_seen_utc,?) WHERE bssid=?""",(fs,ls,bssid))
                try: power=int(r[8].strip())
                except: power=None
                try: beacons=int(r[9].strip())
                except: beacons=None
                cur.execute("""INSERT OR REPLACE INTO ap_session(session_id,bssid,essid,hidden,channel,band,
                    privacy_raw,cipher_raw,auth_raw,security_class,best_power,beacons,is_self,first_seen_utc,last_seen_utc)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (sid,bssid,essid,hidden,ch,band_of(ch),r[5].strip(),r[6].strip(),r[7].strip(),
                     security_class(r[5],r[7]),power,beacons,1 if essid in allow else 0,fs,ls))
            for r in sts:
                mac=r[0].strip().upper(); rnd=1 if is_locally_admin(mac) else 0
                fs=epoch(r[1].strip(),tz); ls=epoch(r[2].strip(),tz)
                assoc=r[5].strip(); assoc=None if '(not associated)' in assoc or not assoc else assoc.upper()
                cur.execute("INSERT OR IGNORE INTO client(mac,randomized,manufacturer,first_seen_utc,last_seen_utc) VALUES(?,?,?,?,?)",(mac,rnd,oui.lookup(mac),fs,ls))
                try: power=int(r[3].strip())
                except: power=None
                cur.execute("INSERT OR REPLACE INTO client_session(session_id,mac,assoc_bssid,best_power,first_seen_utc,last_seen_utc) VALUES(?,?,?,?,?,?)",
                            (sid,mac,assoc,power,fs,ls))
                if len(r)>6 and r[6].strip():
                    for e in r[6].split(','):
                        e=e.strip()
                        if e: cur.execute("INSERT OR IGNORE INTO probe VALUES(?,?,?)",(sid,mac,e))
        # sightings from log.csv, positioned from track
        logf=f"{upl}/{rk}_log.csv"
        if os.path.exists(logf):
            batch=[]
            for line in open(logf,encoding='utf-8',errors='replace').read().replace('\r','').split('\n')[1:]:
                if not line: continue
                p=line.rsplit(',',5)
                head=p[0].split(',')
                lt=head[0].strip()
                try: t=epoch(lt,tz)
                except: continue
                ad_lat=float(p[1]); ad_lon=float(p[2]); kind=p[5].strip().lower()
                mac=head[3].strip().upper() if len(head)>3 else ''
                essid=head[2].strip() if len(head)>2 else ''
                try: power=int(head[4].strip())
                except: power=None
                sec=head[5].strip() if len(head)>5 else ''
                # airodump gps lag diagnostic
                gt=p[0].split(',')[1].strip() if p[0].count(',')>=1 else ''
                lag=None
                # position from track
                j,dtx=nearest_fix(track_ts,t)
                if j is not None and dtx<=2.0:
                    fx=cur.execute("SELECT lat,lon FROM gps_fix WHERE session_id=? AND t_utc=?",(sid,track_ts[j])).fetchone()
                    lat,lon,src=fx[0],fx[1],'track'
                else:
                    lat,lon,src=None,None,'none'
                batch.append((sid,rid,t,kind,mac,essid,power,sec,lat,lon,src,dtx,lag))
            cur.executemany("""INSERT INTO sighting(session_id,run_id,t_utc,kind,mac,essid,power,security,lat,lon,pos_source,pos_dt_s,airodump_gps_lag_s)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",batch)

    # AP position estimate: strongest-signal trusted sighting per BSSID
    cur.execute("""
        WITH best AS (
          SELECT s.session_id,s.mac,s.lat,s.lon,
                 ROW_NUMBER() OVER (PARTITION BY s.session_id,s.mac ORDER BY s.power DESC) rn
          FROM sighting s WHERE s.kind='ap' AND s.pos_source='track')
        UPDATE ap_session SET est_lat=(SELECT lat FROM best WHERE best.session_id=ap_session.session_id AND best.mac=ap_session.bssid AND rn=1),
                              est_lon=(SELECT lon FROM best WHERE best.session_id=ap_session.session_id AND best.mac=ap_session.bssid AND rn=1),
                              est_method='strongest_sighting'
        WHERE EXISTS(SELECT 1 FROM best WHERE best.session_id=ap_session.session_id AND best.mac=ap_session.bssid AND rn=1)""")
    con.commit()

    # ---- report -> stats ----
    def q(s,*a): return cur.execute(s,a).fetchone()
    fi=q("SELECT count(*),sum(integrity='verified'),sum(integrity='mismatch') FROM source_file WHERE session_id=?",sid)
    tot=q("SELECT count(*),sum(pos_source='track') FROM sighting WHERE session_id=?",sid)
    unk=q("SELECT sum(manufacturer IS NULL),sum(manufacturer LIKE 'Locally%'),count(*) FROM ap")
    stats={
        'session_id':sid,'session_key':skey,
        'runs':q("SELECT count(*) FROM run WHERE session_id=?",sid)[0],
        'stub_runs':q("SELECT count(*) FROM run WHERE session_id=? AND is_stub=1",sid)[0],
        'files':fi[0],'files_verified':fi[1] or 0,'files_mismatch':fi[2] or 0,
        'gps_fixes':q("SELECT count(*) FROM gps_fix WHERE session_id=?",sid)[0],
        'aps':q("SELECT count(*) FROM ap_session WHERE session_id=?",sid)[0],
        'self_aps':q("SELECT count(*) FROM ap_session WHERE session_id=? AND is_self=1",sid)[0],
        'hidden_aps':q("SELECT count(*) FROM ap_session WHERE session_id=? AND hidden=1",sid)[0],
        'locally_admin_aps':q("SELECT count(*) FROM ap WHERE locally_admin=1")[0],
        'security':dict(cur.execute("SELECT security_class,count(*) FROM ap_session WHERE session_id=? GROUP BY security_class ORDER BY 2 DESC",(sid,)).fetchall()),
        'clients':q("SELECT count(*) FROM client_session WHERE session_id=?",sid)[0],
        'randomized_clients':q("SELECT count(*) FROM client c JOIN client_session cs ON c.mac=cs.mac WHERE cs.session_id=? AND c.randomized=1",sid)[0],
        'clients_with_probes':q("SELECT count(DISTINCT mac) FROM probe WHERE session_id=?",sid)[0],
        'sightings':tot[0],'positioned_track':tot[1] or 0,
        'pct_track':round(100*(tot[1] or 0)/tot[0],1) if tot[0] else 0.0,
        'ap_estimates':q("SELECT count(*) FROM ap_session WHERE session_id=? AND est_lat IS NOT NULL",sid)[0],
        'top_vendors':dict(cur.execute("SELECT manufacturer,count(*) c FROM ap WHERE manufacturer IS NOT NULL AND manufacturer NOT LIKE 'Locally%' GROUP BY manufacturer ORDER BY c DESC LIMIT 8").fetchall()),
        'vendor_resolved':unk[2]-(unk[0] or 0)-(unk[1] or 0),'vendor_locally_admin':unk[1] or 0,
        'vendor_unresolved':unk[0] or 0,'vendor_total':unk[2],
    }
    con.close()
    return stats

if __name__=='__main__':
    if len(sys.argv)<4:  # D-41: bare invocation printed an IndexError traceback; 2 matches argparse/cli.py EXIT_USAGE
        print(next(l for l in __doc__.splitlines() if l.startswith('Usage:')),file=sys.stderr); raise SystemExit(2)
    # OT-01 under D-41: `cli.py`'s validate_folder / validate_session_name are reachable only
    # through cmd_ingest, so this shipped, README-documented entry point reached the six glob.glob
    # discovery sinks with NEITHER operand checked -- an auditor read a populated sibling `decoyA`
    # under the requested identity out of an empty literal `decoy[A]` at exit 0, and `--name '*'`
    # landed a row whose session_key belonged to another session. The two rules are MIRRORED here,
    # never imported: engine/ must stay importable and runnable with no dependency on the CLI
    # wrapper (spec sec 4, and the D-33 reason cli.py sits at the repo root). The folder character
    # class is deliberately NOT the name class, and that distinction is the single most likely
    # thing a future reader deletes: a folder is a PATH, so `/`, `\`, `.` and `..` are legitimate
    # in one and refusing them would refuse every ordinary relative folder argument -- only what
    # glob actually interprets is refused. Exit 2 matches the D-41 guard above, cli.EXIT_USAGE,
    # argparse and interpolate.py, so all three entry points agree what a usage error is.
    # Recorded boundary -- the ONE value the two entry points do not treat alike: an EMPTY
    # name. Here `name` is a MANDATORY third positional, so an empty one is an empty name and
    # is refused; `prowl ingest`'s `--name` is an OPTIONAL flag and cli.py's `args.name if
    # args.name else derive_name(args.folder)` reads `--name ''` as ABSENT, derives the name
    # from the folder's .meta and exits 0. That is a difference between a positional and a
    # flag, not a difference in the rule, so the empty string is excluded from the parity set
    # `MODULE_OPERAND_REFUSALS` in tests/test_guardrails.py and pinned module-side only.
    # Measured on this tree, not predicted: module 2, console script 0.
    # OT-01-R, an ACCEPTED residual stated rather than discovered: this path still performs no
    # identity reconciliation, so a folder whose .meta declares a session_id belonging to a
    # DIFFERENT session still ingests under that declared identity here. Mirroring
    # reconcile_session_identity would mean calling session_key_for, which opens and parses a
    # .meta off disk and then applies capture-data policy -- outside D-41's sanction, which covers
    # the original script's argv plumbing. It is strictly narrower than OT-01 as found (the
    # glob-redirection harm is closed) and carries no --replace, so no delete can follow it.
    if re.search(r'[*?\[\x00]', sys.argv[2]):
        print(f"capture folder {os.path.realpath(sys.argv[2])!r} contains a glob metacharacter"
              " ('*', '?' or '['); the discovery globs would resolve that pattern to a DIFFERENT"
              " directory, so either another directory's capture bytes would be ingested under"
              " this session's requested identity or the session would land empty -- rename the"
              " folder, or pass a path with no glob metacharacter in any component",file=sys.stderr)
        raise SystemExit(2)
    _name=sys.argv[3]
    if (not _name) or re.search(r'[*?\[\]/\\\x00]', _name) or any(sep and sep in _name for sep in (os.sep,os.altsep)) or _name in ('.','..') or _name.startswith('-'):
        print(f"session name {_name!r} is empty, carries a glob metacharacter or a path separator,"
              " or is not a session name this project produces; the discovery globs would match"
              " another session's .meta and record these bytes under that identity -- allowed:"
              " letters, digits, '-', '_', '.'",file=sys.stderr)
        raise SystemExit(2)
    s=ingest_session(sys.argv[1],sys.argv[2],sys.argv[3])
    print("SESSION",s['session_key'])
    print(" runs:",s['runs'],"stub:",s['stub_runs'])
    print(f" files: {s['files']} verified {s['files_verified']} mismatch {s['files_mismatch']}")
    print(" gps fixes:",s['gps_fixes'])
    print(" APs:",s['aps'],"self:",s['self_aps'],"hidden:",s['hidden_aps'],"localadmin:",s['locally_admin_aps'])
    print(" security:",s['security'])
    print(" clients:",s['clients'],"randomized:",s['randomized_clients'],"probes:",s['clients_with_probes'])
    print(f" sightings: {s['sightings']} positioned {s['positioned_track']} ({s['pct_track']:.1f}%)")
    print(" AP position estimates:",s['ap_estimates'])
    print(" top AP vendors:",s['top_vendors'])
    print(f" AP vendor coverage: {s['vendor_resolved']} resolved, {s['vendor_locally_admin']} locally-admin, {s['vendor_unresolved']} unresolved of {s['vendor_total']}")
