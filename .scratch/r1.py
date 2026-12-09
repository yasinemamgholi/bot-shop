from magic_filter import MagicFilter
from aiogram import F
from aiogram.types import Message, PhotoSize, Chat, User
import datetime
m=Message(message_id=1,date=datetime.datetime.now(),chat=Chat(id=1,type="private"),photo=[PhotoSize(file_id="a",file_unique_id="b",width=1,height=1)])
f=(~F.text.startswith("/"))&(~F.text.in_({"x"}))
print("photo passes not_a_file filter:", f.resolve(m))
from app.utils.xlsx import SheetSpec, write_workbook
for ch in ("\x0b","\x0c","￾"):
    try:
        write_workbook([SheetSpec("t",["a"],[["x"+ch+"y"]])]); print(repr(ch),"ok")
    except Exception as e: print(repr(ch),type(e).__name__)
