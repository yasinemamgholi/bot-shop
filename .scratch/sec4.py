import io, zipfile, time, re
from app.utils.xlsx import read_table, write_workbook, SheetSpec
from app.services.admin.imports import COLUMNS, REQUIRED
def mk(fn):
    src = write_workbook([SheetSpec("t",["SKU","قیمت"],[["A1",5]]) ])
    zin=zipfile.ZipFile(io.BytesIO(src)); out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as zo:
        for i in zin.infolist():
            d=zin.read(i.filename)
            if i.filename=="xl/worksheets/sheet1.xml": d=fn(d)
            zo.writestr(i.filename,d)
    return out.getvalue()
cols=COLUMNS["prices"]
def run(tag,c):
    print(tag,"zip bytes",len(c)); t=time.time()
    try: r=read_table(c,cols,REQUIRED["prices"],1000); print(" OK",len(r.rows))
    except BaseException as e: print(" ",type(e).__name__, ascii(getattr(e,"fa",e))[:70])
    print("  t=%.2f"%(time.time()-t))
# 3000 rows each with 3000 empty cells
cell=b'<c r="%s1" s="0"/>'
def wide(d):
    rows=[]
    for r in range(2,4000):
        rows.append(b'<row r="%d">'%r+b'<c/>'*1800+b'</row>')
    return d.replace(b"</sheetData>",b"".join(rows)+b"</sheetData>")
run("wide",mk(wide))
# many rows w/ ints in A col beyond
def cells(d):
    rows=[b'<row r="%d"><c r="A%d" t="n"><v>1</v></c></row>'%(r,r) for r in range(2,900000)]
    return d.replace(b"</sheetData>",b"".join(rows)+b"</sheetData>")
run("many",mk(cells))
print("---")
run("trunc",mk(lambda d: d[:len(d)//2+40]))
run("garbage",mk(lambda d: b"\x00\xff<<<>>>"))
bl=b'<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa">]>'
run("dtd-sheet",mk(lambda d: bl+d))
run("badcell",mk(lambda d: d.replace(b'<c r="B2"',b'<c r="B2" t="b"').replace(b"<v>5</v>",b"<v>zz</v>")))
run("badnum",mk(lambda d: d.replace(b'<is><t>A1</t></is>',b'<is><t>A1</t></is>').replace(b'<v>5</v>',b'<v>1e999999</v>')))
