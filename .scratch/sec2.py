import io, zipfile, time, tracemalloc
from app.utils.xlsx import read_table, write_workbook, SheetSpec
from app.services.admin.imports import COLUMNS, REQUIRED
b = write_workbook([SheetSpec("t",["a","b"],[["=1+1","+cmd"],["@x","-1"]])])
z=zipfile.ZipFile(io.BytesIO(b)); x=z.read("xl/worksheets/sheet1.xml").decode(); print(x[x.find("<sheetData>"):])
def mk(fn, name="xl/worksheets/sheet1.xml"):
    src = write_workbook([SheetSpec("t",["SKU","قیمت"],[["A1",5]])])
    zin=zipfile.ZipFile(io.BytesIO(src)); out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as zo:
        for i in zin.infolist():
            d=zin.read(i.filename)
            if i.filename==name: d=fn(d)
            zo.writestr(i.filename,d)
    return out.getvalue()
cols=COLUMNS["prices"]
def run(tag,c):
    t=time.time()
    try: r=read_table(c,cols,REQUIRED["prices"],1000); print(tag,"OK",ascii(r.rows[:2]),ascii(r.errors[:2]))
    except BaseException as e: print(tag,type(e).__name__, ascii(getattr(e,"fa",e))[:60])
    print("  t=%.2f"%(time.time()-t))
import re
run("base",mk(lambda d:d))
run("dim",mk(lambda d: re.sub(rb'<dimension ref="[^"]*" ?/>', b'<dimension ref="A1:XFD1048576"/>', d)))
run("ent",mk(lambda d: b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]>'+d.split(b"?>",1)[-1] if d.startswith(b"<?xml") else b'<!DOCTYPE x [<!ENTITY a "aaaa">]>'+d))
# billion laughs
bl=b'<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;"><!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]>'
run("bl",mk(lambda d: bl+d.replace(b"<sheetData>",b"<sheetData>")))
# forged sizes: header says small, actual huge
big=mk(lambda d: d.replace(b"<sheetData>", b"<sheetData>"+b"<row r='9999'><c r='A9999'><v>1</v></c></row>"*0)+b" "*0)
# many empty rows beyond cap
rows=b"".join(b'<row r="%d"><c r="A%d" t="inlineStr"><is><t>x</t></is></c></row>'%(i,i) for i in range(3,5200))
run("scan",mk(lambda d: d.replace(b"</sheetData>",rows+b"</sheetData>")))
# row with huge column count
cells=b"".join(b'<c r="%s1" t="n"><v>1</v></c>'%b"A" for _ in range(0))
# huge cell string
run("bigcell",mk(lambda d: d.replace(b"</sheetData>",b'<row r="5"><c r="A5" t="inlineStr"><is><t>'+b"x"*(30*1024*1024)+b'</t></is></c></row></sheetData>')))
tracemalloc.start()
rows=[[i,str(i),"u","name x","0912",None,None,1,2,3,4,5,None,None,6,False,False,False] for i in range(50000)]
t=time.time(); b=write_workbook([SheetSpec("c",["h"]*18,rows)]); print("export50k",time.time()-t, tracemalloc.get_traced_memory()[1]/1e6, len(b))
