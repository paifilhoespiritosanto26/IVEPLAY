"""Static PIX BR Code builder for the isolated pilot; does not confirm payments."""
import binascii
import re
import unicodedata

def tlv(tag,value):
    size=len(value.encode("ascii"))
    if not 1<=size<=99:
        raise ValueError("Invalid BR Code field length")
    return f"{tag}{size:02d}{value}"

def merchant_text(value,limit):
    normalized=unicodedata.normalize("NFKD",value).encode("ascii","ignore").decode("ascii").upper()
    normalized=" ".join(re.sub(r"[^A-Z0-9 .,'&/-]"," ",normalized).split())
    if not normalized or len(normalized)>limit:
        raise ValueError("Invalid merchant text")
    return normalized

def build_pix(key,holder,city,amount_cents,txid="***"):
    if not isinstance(key,str) or not key.isascii() or not 1<=len(key)<=77 or any(ord(c)<33 or ord(c)>126 for c in key):
        raise ValueError("Invalid PIX key")
    if type(amount_cents) is not int or not 1<=amount_cents<=10000000:
        raise ValueError("Invalid amount")
    if not isinstance(txid,str) or not re.fullmatch(r"(?:[A-Za-z0-9]{1,25}|\*\*\*)",txid):
        raise ValueError("Invalid reference")
    amount=f"{amount_cents//100}.{amount_cents%100:02d}"
    payload="".join((tlv("00","01"),tlv("26",tlv("00","br.gov.bcb.pix")+tlv("01",key)),tlv("52","0000"),tlv("53","986"),tlv("54",amount),tlv("58","BR"),tlv("59",merchant_text(holder,25)),tlv("60",merchant_text(city,15)),tlv("62",tlv("05",txid))))+"6304"
    return payload+f"{binascii.crc_hqx(payload.encode('ascii'),0xffff):04X}"
