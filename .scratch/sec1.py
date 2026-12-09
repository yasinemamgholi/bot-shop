import io, zipfile, time, tracemalloc
from app.utils.xlsx import read_table, write_workbook, SheetSpec, Column
from app.services.admin.imports import COLUMNS, REQUIRED, MAX_ROWS
import openpyxl
# 1 write injection
b = write_workbook([SheetSpec("t",["a","b"],[["=1+1","+cmd"],["@x","-1"],["\t=1","ok"]])])
z=zipfile.ZipFile(io.BytesIO(b)); print([n for n in z.namelist()])
print(z.read("xl/worksheets/sheet1.xml")[:600])
wb=openpyxl.load_workbook(io.BytesIO(b)); print([[c.value for c in r] for r in wb.active.iter_rows()], [c.data_type for r in wb.active.iter_rows() for c in r])
def mk(sheet_xml, extra=None):
    src = write_workbook([SheetSpec("t",["SKU","قیمت"],[["A1",5]])])
    zin=zipfile.ZipFile(io.BytesIO(src)); out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as zo:
        for i in zin.infolist():
            d=zin.read(i.filename)
            if i.filename=="xl/worksheets/sheet1.xml": d=sheet_xml(d)
            zo.writestr(i.filename,d)
    return out.getvalue()
cols=COLUMNS["prices"]
# 2 dimension
c=mk(lambda d: d.replace(b'<dimension ref="A1:B2"/>', b'<dimension ref="A1:XFD1048576"/>'))
print(c[:0], b'XFD' in zipfile.ZipFile(io.BytesIO(c)).read("xl/worksheets/sheet1.xml"))
t=time.time()
try: print(read_table(c,cols,REQUIRED["prices"],1000))
except Exception as e: print(type(e), e)
print(time.time()-t)
# 3 entity
c=mk(lambda d: b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]>'+d.split(b"?>",1)[1].replace(b"<sheetData>",b"<sheetData>"))
try: print(read_table(c,cols,REQUIRED["prices"],1000))
except Exception as e: print("ENT",type(e), str(e)[:100])
# 4 malformed sheet xml
c=mk(lambda d: d[:len(d)//2])
try: print(read_table(c,cols,REQUIRED["prices"],1000))
except Exception as e: print("MAL",type(e), str(e)[:100])
# 5 memory export 50k
tracemalloc.start()
rows=[[i,str(i),"u","name x","09123456789",None,None,1,2,3,4,5,None,None,6,False,False,False] for i in range(50000)]
t=time.time(); b=write_workbook([SheetSpec("c",["h"]*18,rows)]); print(time.time()-t, tracemalloc.get_traced_memory()[1]/1e6, len(b))
