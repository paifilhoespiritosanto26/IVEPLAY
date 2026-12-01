"""Unit tests for static PIX payloads; synthetic data only, no payments."""
import unittest
import binascii
from firestore_pix import build_pix

def parse_tlv(payload):
    fields={}
    while payload:
        tag=payload[:2]
        size=int(payload[2:4])
        value=payload[4:4+size]
        if len(value)!=size or tag in fields:
            raise ValueError("Invalid TLV")
        fields[tag]=value
        payload=payload[4+size:]
    return fields

class PixTests(unittest.TestCase):
    def test_payload_and_amount(self):
        value=build_pix("seller@example.com","Loja São José","Vitória",3050,"TEST123")
        fields=parse_tlv(value)
        self.assertEqual(fields["00"],"01")
        self.assertEqual(fields["53"],"986")
        self.assertEqual(fields["54"],"30.50")
        self.assertEqual(fields["58"],"BR")
        self.assertEqual(fields["59"],"LOJA SAO JOSE")
        self.assertEqual(fields["60"],"VITORIA")
        self.assertEqual(parse_tlv(fields["26"]),{"00":"br.gov.bcb.pix","01":"seller@example.com"})
        self.assertEqual(parse_tlv(fields["62"])["05"],"TEST123")
        self.assertEqual(fields["63"],f"{binascii.crc_hqx(value[:-4].encode('ascii'),0xffff):04X}")
    def test_default_reference_and_cent(self):
        fields=parse_tlv(build_pix("seller@example.com","Seller","Vitoria",1))
        self.assertEqual(fields["54"],"0.01")
        self.assertEqual(parse_tlv(fields["62"])["05"],"***")
    def test_invalid_inputs(self):
        for amount in (0,-1,1.5,True,10000001):
            with self.subTest(amount=amount),self.assertRaises(ValueError):
                build_pix("seller@example.com","Seller","Vitoria",amount)
        for key in ("","a b","é","a"*78):
            with self.subTest(key=key),self.assertRaises(ValueError):
                build_pix(key,"Seller","Vitoria",100)
        with self.assertRaises(ValueError):
            build_pix("seller@example.com","Seller","Vitoria",100,"BAD!")
