"""Commercial PIX checkout orchestration. Not mounted in the web application.

The repository must authenticate every call and atomically enforce reservation,
payment index and database guards. Provider calls are outside transactions.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import time
from asaas_payment_reconciliation import ReconciliationError, retrieve_commercial_mac_payment
from mac_commercial_pix_transport import create_reserved_pix, retrieve_pix_qr, find_reserved_pix
from mac_commercial_pix_binding import bind_pix
from mac_commercial_pix_qr import verify_pending_pix, format_pix_qr


class CommercialPixCheckout:
    def __init__(self, repository, *, clock=time.time,
                 create=create_reserved_pix, retrieve=retrieve_commercial_mac_payment,
                 qr=retrieve_pix_qr, find=find_reserved_pix):
        self.repository = repository
        self.clock = clock
        self.create = create
        self.retrieve = retrieve
        self.qr = qr
        self.find = find

    def charge(self, order_id, installation_id, device_key):
        now = int(self.clock())
        due = (datetime.fromtimestamp(now, ZoneInfo("America/Sao_Paulo")).date()
               + timedelta(days=1)).isoformat()
        args = (order_id, installation_id, device_key)
        # A committed exclusive reservation is mandatory. A second call
        # must fail here, before any provider POST.
        payload = self.repository.reserve(*args, now=now, due_date=due)
        payment_id = self.create(payload)
        # Preserve known ID even if independent lookup or binding fails.
        self.repository.record_provider_id(*args, payment_id=payment_id)
        payment = self.retrieve(payment_id)
        if not isinstance(payment, dict) or payment.get("id") != payment_id:
            raise ReconciliationError("Commercial payment identity mismatch")
        self.repository.bind(*args, payment=payment, now=int(self.clock()))
        return {"order_id": order_id, "payment_id": payment_id,
                "status": "payment_bound", "access_granted": False}

    def recover_known_charge(self, order_id, installation_id, device_key):
        # Recover a known ID or perform one exact-reference read-only lookup.
        # Never issue another POST, even if no match is found.
        args=(order_id,installation_id,device_key)
        pid=self.repository.read_reserved_candidate(*args,now=int(self.clock()))
        snapshot=None
        if pid is None:
            snapshot=self.repository.read_reserved_reference(*args,now=int(self.clock()))
            order,device,pending=snapshot
            pid=self.find(order)
        payment=self.retrieve(pid)
        if not isinstance(payment,dict) or payment.get("id")!=pid:
            raise ReconciliationError("Commercial payment identity mismatch")
        if snapshot is not None:
            # Validate the complete binding before persisting a discovered ID.
            bind_pix(order,device,pending,payment,None,now=int(self.clock()))
            self.repository.record_provider_id(*args,payment_id=pid)
        self.repository.bind(*args,payment=payment,now=int(self.clock()))
        return {"order_id":order_id,"status":"payment_bound","access_granted":False}

    def read_qr(self, order_id, installation_id, device_key):
        args = (order_id, installation_id, device_key)
        before = self.repository.read_bound(*args)
        order, device, pending, index = before
        payment_id = order["payment_id"]
        payment = self.retrieve(payment_id)
        verify_pending_pix(order, device, pending, index, payment, now=int(self.clock()))
        raw_qr = self.qr(payment_id)
        if self.repository.read_bound(*args) != before:
            raise ReconciliationError("Commercial PIX order changed")
        # A receipt may arrive while QR is retrieved. Do not advertise a paid QR.
        payment = self.retrieve(payment_id)
        result = format_pix_qr(order, device, pending, index, payment, raw_qr,
                               now=int(self.clock()))
        if self.repository.read_bound(*args) != before:
            raise ReconciliationError("Commercial PIX order changed")
        return result
