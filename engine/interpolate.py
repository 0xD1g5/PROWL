#!/usr/bin/env python3
"""Interpolation pass: upgrade sightings that fall in a GPS gap from
pos_source='none' to 'interp', but ONLY when a per-gap safety gate passes.
Never extrapolates past the ends of the track. Every upgraded row is flagged
and given an error radius so the UI can render it as an estimate.
Usage: interpolate.py <db> [--max-gap S] [--max-implied-mph N] [--straight R]
"""
import sys, sqlite3, math, bisect

MAX_GAP_S       = 120.0   # gaps longer than this are never interpolated
MAX_IMPLIED_MPH = 90.0    # chord distance/time above this = GPS jump, not driving
STRAIGHT_RATIO  = 1.6     # pre-gap path length / chord; higher = too twisty to trust

def hav(a1,o1,a2,o2):
    R=6371000.0; p1,p2=math.radians(a1),math.radians(a2); dl=math.radians(o2-o1)
    x=math.sin((p2-p1)/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(x))

def interpolate(db, max_gap=MAX_GAP_S, max_mph=MAX_IMPLIED_MPH, straight=STRAIGHT_RATIO):
    """Upgrade in-gap sightings to pos_source='interp' in the SQLite file at path `db`; return a stats dict.
    The pass is DB-wide: every session with has_track=1 is processed, and every returned total is
    across the whole database, not one session.
    """

    con=sqlite3.connect(db); cur=con.cursor()
    sessions=[r[0] for r in cur.execute("SELECT id FROM session WHERE has_track=1")]
    grand={'upgraded':0,'gaps':0,'gaps_used':0,'skipped_len':0,'skipped_speed':0,'skipped_twisty':0}

    for sid in sessions:
        fixes=cur.execute("SELECT t_utc,lat,lon FROM gps_fix WHERE session_id=? ORDER BY t_utc",(sid,)).fetchall()
        if len(fixes)<2: continue
        T=[f[0] for f in fixes]
        # find gaps
        for i in range(1,len(fixes)):
            g=T[i]-T[i-1]
            if g<=3: continue
            grand['gaps']+=1
            t0,la0,lo0=fixes[i-1]; t1,la1,lo1=fixes[i]
            chord=hav(la0,lo0,la1,lo1)
            implied_mph=(chord/g)*2.23694
            # pre-gap path length over ~the gap's duration, for a straightness ratio
            j=bisect.bisect_left(T,t0-g); j=max(0,j)
            path=sum(hav(fixes[k-1][1],fixes[k-1][2],fixes[k][1],fixes[k][2]) for k in range(j+1,i))
            ratio=(path/chord) if chord>1 else 1.0
            if g>max_gap: grand['skipped_len']+=1; continue
            if implied_mph>max_mph: grand['skipped_speed']+=1; continue
            if ratio>straight: grand['skipped_twisty']+=1; continue
            grand['gaps_used']+=1
            # error radius: half the chord is the worst-case off-line error for a straight run
            err=max(15.0, chord/2.0)
            rows=cur.execute("""SELECT id,t_utc FROM sighting
                WHERE session_id=? AND pos_source='none' AND t_utc>? AND t_utc<?""",(sid,t0,t1)).fetchall()
            ups=[]
            for sidr,ts in rows:
                frac=(ts-t0)/g
                lat=la0+(la1-la0)*frac; lon=lo0+(lo1-lo0)*frac
                ups.append((lat,lon,'interp',err,sidr))
            cur.executemany("UPDATE sighting SET lat=?,lon=?,pos_source=?,pos_err_m=? WHERE id=?",ups)
            grand['upgraded']+=len(ups)

        # refresh AP estimates to include interp sightings, but prefer track-based when available
        cur.execute("""
          WITH ranked AS (
            SELECT session_id,mac,lat,lon,pos_source,
              ROW_NUMBER() OVER (PARTITION BY session_id,mac
                ORDER BY (pos_source='track') DESC, power DESC) rn
            FROM sighting WHERE session_id=? AND kind='ap' AND pos_source IN ('track','interp'))
          UPDATE ap_session SET
            est_lat=(SELECT lat FROM ranked WHERE ranked.session_id=ap_session.session_id AND ranked.mac=ap_session.bssid AND rn=1),
            est_lon=(SELECT lon FROM ranked WHERE ranked.session_id=ap_session.session_id AND ranked.mac=ap_session.bssid AND rn=1),
            est_method=(SELECT CASE WHEN pos_source='track' THEN 'strongest_sighting' ELSE 'strongest_interp' END
                        FROM ranked WHERE ranked.session_id=ap_session.session_id AND ranked.mac=ap_session.bssid AND rn=1)
          WHERE EXISTS(SELECT 1 FROM ranked WHERE ranked.session_id=ap_session.session_id AND ranked.mac=ap_session.bssid AND rn=1)""",(sid,))
    con.commit()

    def q(s,*a): return cur.execute(s,a).fetchone()
    tot=q("SELECT count(*),sum(pos_source='track'),sum(pos_source='interp'),sum(pos_source='none') FROM sighting")
    err=q("SELECT round(min(pos_err_m)),round(avg(pos_err_m)),round(max(pos_err_m)) FROM sighting WHERE pos_source='interp'")
    ap=q("SELECT count(*),sum(est_method='strongest_sighting'),sum(est_method='strongest_interp') FROM ap_session WHERE est_lat IS NOT NULL")
    n=tot[0] or 0
    stats={**grand,
           'sightings':n,'track':tot[1] or 0,'interp':tot[2] or 0,'none':tot[3] or 0,
           'pct_track':round(100*(tot[1] or 0)/n,1) if n else 0.0,
           'pct_interp':round(100*(tot[2] or 0)/n,1) if n else 0.0,
           'pct_none':round(100*(tot[3] or 0)/n,1) if n else 0.0,
           'err_min_m':err[0],'err_avg_m':err[1],'err_max_m':err[2],
           'ap_estimates':ap[0],'ap_estimates_track':ap[1] or 0,'ap_estimates_interp':ap[2] or 0}
    con.close()
    return stats

if __name__=='__main__':
    if len(sys.argv)<2:  # D-41: bare invocation printed an IndexError traceback; 2 matches argparse/cli.py EXIT_USAGE
        print(next(l for l in __doc__.splitlines() if l.startswith('Usage:')),file=sys.stderr); raise SystemExit(2)
    args=sys.argv[2:]
    def opt(flag,d):
        # NOT `from cli import positive_float`: engine/ must stay importable and runnable with no
        # dependency on the CLI wrapper (spec §4, and D-33's reason for putting cli.py at the repo
        # root rather than inside engine/), so the rule is duplicated here on purpose and the
        # PARITY between the two entry points is what a test pins, not the sharing.
        # One deliberate asymmetry: cli.py::straightness also floors --straight at 1.0 (a
        # path/chord ratio below 1.0 is geometrically impossible), while this opt applies only the
        # finite-and-positive rule to all three flags. The module entry point is a diagnostic
        # path, and `> 0` is the property that stops a gate being DISABLED, so the parity test
        # asserts the gate-disabling set -- nan, inf, 0, -1 -- and NOT the sub-1.0 ratio, which
        # stays a console-script-only refinement. No test may be read as promising parity on it.
        if flag not in args: return d
        i=args.index(flag)+1
        if i>=len(args):  # D-41/WR-03: the missing bounds check here was the IndexError
            print(f"{flag} needs a value",file=sys.stderr); raise SystemExit(2)
        try: v=type(d)(args[i])
        except ValueError:
            print(f"{flag}: {args[i]!r} is not a number",file=sys.stderr); raise SystemExit(2) from None
        if not math.isfinite(v) or v<=0:  # T-02-14: every comparison against nan is False, so nan DISABLES the gate
            print(f"{flag}: {args[i]!r} must be a finite positive number",file=sys.stderr); raise SystemExit(2)
        return v
    s=interpolate(sys.argv[1],opt('--max-gap',MAX_GAP_S),opt('--max-implied-mph',MAX_IMPLIED_MPH),opt('--straight',STRAIGHT_RATIO))
    print(f"gaps: {s['gaps']} total, {s['gaps_used']} interpolated, "
          f"skipped: {s['skipped_len']} too-long / {s['skipped_speed']} gps-jump / {s['skipped_twisty']} too-twisty")
    print(f"sightings upgraded none->interp: {s['upgraded']}")
    print(f"sightings now: {s['sightings']}  track {s['track']} ({s['pct_track']:.1f}%)  interp {s['interp']} ({s['pct_interp']:.1f}%)  none {s['none']} ({s['pct_none']:.1f}%)")
    print("interp error radius (m): ", (s['err_min_m'],s['err_avg_m'],s['err_max_m']))
    print(f"AP estimates: {s['ap_estimates']} (track {s['ap_estimates_track']}, interp-only {s['ap_estimates_interp']})")
