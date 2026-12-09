import io, zipfile, sys
sys.path.insert(0,'.')
from app.utils.xlsx import write_workbook, SheetSpec, read_table, Column
c=write_workbook([SheetSpec('a',['sku','price'],[['a',1]])])
zi=zipfile.ZipFile(io.BytesIO(c)); out=io.BytesIO()
with zipfile.ZipFile(out,'w') as zo:
    for i in zi.infolist():
        d=zi.read(i.filename)
        if i.filename=='xl/worksheets/sheet1.xml': d=d[:len(d)//2+40]
        zo.writestr(i.filename,d)
try: read_table(out.getvalue(),[Column('sku','sku'),Column('price','price')],['sku'],10)
except BaseException as e: print(type(e),e)
