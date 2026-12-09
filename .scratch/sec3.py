import time
from app.utils.xlsx import write_workbook, SheetSpec
rows=[[i,str(i),"u","name x","0912",None,None,1,2,3,4,5,None,None,6,False,False,False] for i in range(50000)]
t=time.time(); b=write_workbook([SheetSpec("c",["h"]*18,rows)]); print("export50k",time.time()-t,len(b))
