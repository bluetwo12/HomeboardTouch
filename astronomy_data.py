"""Location-based sky calculations, local only, using Astronomy Engine."""
import math
import astronomy as a

PHASES=("New moon","Waxing crescent","First quarter","Waxing gibbous","Full moon","Waning gibbous","Last quarter","Waning crescent")
QUARTERS=("New moon","First quarter","Full moon","Last quarter")
PLANETS=(a.Body.Mercury,a.Body.Venus,a.Body.Mars,a.Body.Jupiter,a.Body.Saturn)

def horizontal(body, when, observer):
    eq=a.Equator(body,when,observer,True,True)
    return a.Horizon(when,observer,eq.ra,eq.dec,a.Refraction.Normal)

def sky(weather, now=None):
    lat,lon=float(weather["lat"]),float(weather["lon"])
    if not math.isfinite(lat) or not math.isfinite(lon) or not -90<=lat<=90 or not -180<=lon<=180:
        raise ValueError("Configure valid weather coordinates for astronomy.")
    now=now or a.Time.Now()
    observer=a.Observer(lat,lon)
    moon_angle=a.MoonPhase(now)
    illumination=a.Illumination(a.Body.Moon,now).phase_fraction
    nearest=round(moon_angle/90)
    phase=QUARTERS[nearest%4] if abs(moon_angle-nearest*90)<3 else PHASES[1+2*int(moon_angle/90)]
    quarter=a.SearchMoonQuarter(now)
    milestones=[]
    for _ in range(4):
        milestones.append({"name":QUARTERS[quarter.quarter],"utc":str(quarter.time)})
        quarter=a.NextMoonQuarter(quarter)
    # Find useful naked-eye viewing opportunities in the next 24 hours.
    # A 30-minute grid gives an approximate best time, not exact rise/set moments.
    best={}
    for n in range(49):
        t=now.AddDays(n/48)
        if horizontal(a.Body.Sun,t,observer).altitude>-6:
            continue
        for planet in PLANETS:
            pos=horizontal(planet,t,observer)
            if pos.altitude<10 or a.AngleFromSun(planet,t)<12:
                continue
            if planet.name not in best or pos.altitude>best[planet.name]["altitude"]:
                best[planet.name]={"name":planet.name,"utc":str(t),"altitude":pos.altitude,"azimuth":pos.azimuth}
    planets=sorted(best.values(),key=lambda p:p["utc"])
    for p in planets:
        p["altitude"]=round(p["altitude"])
        p["azimuth"]=round(p["azimuth"])
    upcoming=[]
    for year in (now.Utc().year,now.Utc().year+1):
        s=a.Seasons(year)
        for event,label in ((s.mar_equinox,"March equinox"),(s.jun_solstice,"June solstice"),(s.sep_equinox,"September equinox"),(s.dec_solstice,"December solstice")):
            if event.ut>=now.ut:
                upcoming.append({"name":label,"utc":str(event)})
    return {"as_of":str(now),"moon":{"phase":phase,"phase_index":int(moon_angle/45+.5)%8,
            "illumination":round(illumination*100)},"milestones":milestones,"planets":planets,"season":upcoming[0] if upcoming else None}
