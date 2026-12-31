"""Shared household profiles, tasks, notes, countdowns and dashboard preferences."""
import copy
import json
import re
import threading
import uuid
from datetime import date, timedelta
from pathlib import Path

from household_auth import write_private_json
from meal_planning import day

WIDGETS = ("clock","now","astro","steps","packages","spotify","family-summary","timer-widget")
DEFAULT_LAYOUT = [{"id":k,"visible":True,"size":"normal"} for k in WIDGETS]
KINDS = ("profiles","tasks","announcements","countdowns","rewards")

def points(value, minimum=0):
    if type(value) is not int or not minimum <= value <= 10000:
        raise ValueError("Choose a whole number of points between %d and 10000." % minimum)
    return value

def balance(data, member):
    return sum(x["points"] for x in data["point_history"] if x["member"] == member)


def label(value, maximum=200, required=True):
    if not isinstance(value,str) or len(value.strip())>maximum or (required and not value.strip()):
        raise ValueError("Enter valid text (up to %d characters)." % maximum)
    return value.strip()


def period(today, recurrence):
    if recurrence == "daily":
        return today.isoformat()
    if recurrence == "weekly":
        return (today-timedelta(days=today.weekday())).isoformat()
    if recurrence == "monthly":
        return today.strftime("%Y-%m")
    return "once"


class FamilyStore:
    def __init__(self, root, legacy_display=None):
        self.path=Path(root)/"family.json"
        self.lock=threading.RLock()
        self.legacy_display=dict(legacy_display or {})

    def load(self):
        initial={k:[] for k in KINDS}
        initial["layout"]=copy.deepcopy(DEFAULT_LAYOUT)
        initial["point_history"]=[]
        if self.path.exists():
            initial.update(json.loads(self.path.read_text(encoding="utf-8")))
        # Migrate the old Display switches into the single dashboard layout.
        # Keep either old hide setting effective until the user changes the layout.
        if not initial.get("layout_visibility_migrated"):
            for widget in initial["layout"]:
                key={"steps":"show_steps","spotify":"show_spotify"}.get(widget["id"])
                if key and self.legacy_display.get(key) is False:
                    widget["visible"]=False
            initial["layout_visibility_migrated"]=True
        return initial

    def layout(self):
        with self.lock:
            return copy.deepcopy(self.load()["layout"])

    def widget_visible(self, widget_id):
        return next((item["visible"] for item in self.layout() if item["id"]==widget_id),True)

    def view(self, data, today):
        result=copy.deepcopy(data)
        result.pop("layout_visibility_migrated",None)
        for task in result["tasks"]:
            task["done"]=task.get("completed_period")==period(today,task["recurrence"])
        for profile in result["profiles"]:
            profile["points"]=balance(data,profile["id"])
        # Only recent activity is sent to clients; the complete ledger remains on disk.
        result["point_history"]=result["point_history"][-30:][::-1]
        result["today"]=today.isoformat()
        return result

    def get(self):
        with self.lock:
            return self.view(self.load(),date.today())

    def mutate(self, request):
        if not isinstance(request,dict):
            raise ValueError("Invalid household request.")
        with self.lock:
            data=self.load()
            today=date.today()
            action=request.get("action")
            kind=request.get("kind")
            if action=="layout":
                layout=request.get("layout")
                if not isinstance(layout,list) or len(layout)!=len(WIDGETS) or any(not isinstance(x,dict) or set(x)!={"id","visible","size"} or type(x["visible"]) is not bool or x["size"] not in ("compact","normal","large") or x["id"] not in WIDGETS for x in layout) or {x["id"] for x in layout}!=set(WIDGETS):
                    raise ValueError("Invalid dashboard layout.")
                data["layout"]=layout
            elif action=="redeem" and kind=="rewards":
                reward=next((x for x in data["rewards"] if x["id"]==request.get("id")),None)
                member=request.get("member")
                if not reward or not any(p["id"]==member for p in data["profiles"]):
                    raise ValueError("Choose an existing reward and family member.")
                if balance(data,member)<reward["cost"]:
                    raise ValueError("Not enough points for this reward.")
                if len(data["point_history"])>=20000:
                    raise ValueError("Points history is full. Contact the server owner.")
                data["point_history"].append({"member":member,"points":-reward["cost"],"title":reward["title"],"date":today.isoformat(),"kind":"reward"})
            elif kind not in KINDS:
                raise ValueError("Unknown household item.")
            else:
                items=data[kind]
                key=request.get("id")
                existing=next((x for x in items if x["id"]==key),None)
                if action=="delete":
                    if not existing:
                        raise ValueError("Item not found.")
                    items.remove(existing)
                    if kind=="profiles":
                        for task in data["tasks"]:
                            if task["assignee"]==key:
                                task["assignee"]=""
                elif action=="complete" and kind=="tasks":
                    if not existing or type(request.get("done")) is not bool:
                        raise ValueError("Invalid task completion.")
                    current=period(today,existing["recurrence"])
                    done=existing.get("completed_period")==current
                    entry=next((x for x in data["point_history"] if x.get("task")==key and x.get("period")==current),None)
                    if request["done"] and not done and not entry and existing.get("assignee") and existing.get("points",0)>0:
                        if len(data["point_history"])>=20000:
                            raise ValueError("Points history is full. Contact the server owner.")
                        data["point_history"].append({"member":existing["assignee"],"points":existing["points"],
                            "title":existing["title"],"date":today.isoformat(),"kind":"task","task":key,"period":current})
                    elif not request["done"] and done and entry:
                        if balance(data,entry["member"])<entry["points"]:
                            raise ValueError("These points have already been spent; cannot undo this completion.")
                        data["point_history"].remove(entry)
                    existing["completed_period"]=current if request["done"] else ""
                elif action=="save":
                    raw=request.get("item")
                    if not isinstance(raw,dict) or (key and not existing):
                        raise ValueError("Invalid item.")
                    if not existing and len(items)>=250:
                        raise ValueError("Too many household items.")
                    item={"id":key or uuid.uuid4().hex,"title":label(raw.get("title"),100)}
                    if kind=="profiles":
                        color=raw.get("color","#a8d4ff")
                        if not isinstance(color,str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",color):
                            raise ValueError("Choose a valid profile color.")
                        calendars=raw.get("calendars",[])
                        if not isinstance(calendars,list) or len(calendars)>40 or any(not isinstance(c,str) or not 1<=len(c)<=500 for c in calendars):
                            raise ValueError("Invalid calendar selection.")
                        item.update(color=color,avatar=label(raw.get("avatar",""),16,False),calendars=list(dict.fromkeys(calendars)))
                    elif kind=="tasks":
                        category=raw.get("category")
                        recurrence=raw.get("recurrence","once")
                        if category not in ("chore","todo","reminder") or recurrence not in ("once","daily","weekly","monthly"):
                            raise ValueError("Invalid task type or repeat frequency.")
                        assignee=raw.get("assignee","")
                        if assignee and not any(p["id"]==assignee for p in data["profiles"]):
                            raise ValueError("Choose an existing family member.")
                        due=raw.get("due","")
                        if due:
                            due=day(due).isoformat()
                        item.update(category=category,recurrence=recurrence,assignee=assignee,
                                    due=due,list=label(raw.get("list","Household"),60),points=points(raw.get("points",existing.get("points",0) if existing else 0)),
                                    completed_period=existing.get("completed_period","") if existing and existing["recurrence"]==recurrence else "")
                    elif kind=="rewards":
                        item["cost"]=points(raw.get("cost"),1)
                    elif kind=="announcements":
                        item["body"]=label(raw.get("body",""),500,False)
                    elif kind=="countdowns":
                        item["date"]=day(raw.get("date")).isoformat()
                    if existing:
                        items[items.index(existing)]=item
                    else:
                        items.append(item)
                else:
                    raise ValueError("Invalid household action.")
            write_private_json(self.path,data)
            return self.view(data,today)
