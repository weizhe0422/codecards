import semantic_cards as sc

PROMPT=sc.PROMPT+"""
必須依照 system_name 與 glossary 解讀縮寫，勿以一般字面意思代換。不能從欄位或操作名稱推論其他交易、權限、表單欄位、鎖或錯誤。precondition 只填此卡片直接出現的判斷式或其白話說明。exception 只在有直接拋錯證據時填入，並寫出原始錯誤代碼。若不明就留空。"""
EXAMPLE='BOOK = 圖書，BOOK_INVENTORY = 圖書庫存，RESERVATION = 圖書預約紀錄，p_qty = 申請量，v_available = 可用量。'
def request(row,ev,scope,glossary):
    if not isinstance(glossary,str) or len(glossary)>600:raise ValueError('詞彙表限 600 字。')
    return dict(system_name=sc.clean(scope['system'],120),glossary=sc.clean(glossary,600),**sc.payload(row,ev))
