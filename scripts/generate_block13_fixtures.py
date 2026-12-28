"""Generate cross-language fixtures from the real desktop calculation + encoder."""
from pathlib import Path
from tempfile import TemporaryDirectory
from dataclasses import replace
from decimal import Decimal
import json
from app.mobile_snapshot import capture,seal,encode_rations_used
from app.mobile_compact import project,encode,expand
from app.shopping_models import PantryEntry,RequirementKind
from app.planning_models import PERIOD_DAYS
from app.shopping_qr import qr_matrix
from PIL import Image,ImageDraw
from test_block12 import setup,ORIGIN,STAMP
def generate(destination):
    destination=Path(destination);destination.mkdir(parents=True,exist_ok=True);cases=[]
    with TemporaryDirectory() as t:
        for mode,days in PERIOD_DAYS.items():
            repo,plans,_,shop,_,ids=setup(Path(t)/(mode+'.db'),mode)
            shop.freezer().set_balance(ids[0],3)
            old=plans.load_active();p=replace(old,slots=tuple(replace(s,frozen_used=1 if i==0 else 2 if i==2 else 0) for i,s in enumerate(old.slots)))
            _,req,_=shop.draft_context(p);entries=[PantryEntry(r.key,r.kind,Decimal(0),unit=r.unit) for r in req if r.kind==RequirementKind.QUANTIFIED]
            shop.save_draft(old,p,entries)
            keys={};packet=capture(repo.path,source_id=ORIGIN,captured_at=STAMP,item_preimages=keys)
            del packet["plan"]["rations_v4"];packet["plan"]["rations_used"]=encode_rations_used(p.slots);packet=seal(packet)
            w=project(packet,keys);frame=encode(w);matrix=qr_matrix(frame)
            scale=6;img=Image.new('RGB',(len(matrix)*scale,len(matrix)*scale),'white');draw=ImageDraw.Draw(img)
            for y,row in enumerate(matrix):
                for x,dark in enumerate(row):
                    if dark:draw.rectangle((x*scale,y*scale,(x+1)*scale-1,(y+1)*scale-1),fill='black')
            img.save(destination/(mode+'.png'))
            cases.append(dict(mode=mode,packet=packet,wire=w,frame=frame,expected=expand(w),chars=len(frame),png=mode+'.png'))
    (destination/'cases.json').write_text(json.dumps(cases,ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':
    import sys
    generate(sys.argv[1])
