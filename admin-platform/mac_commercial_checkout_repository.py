"""Commercial checkout repository. Internal only; not mounted.

Uses the dedicated commercial client and rechecks its guard inside each
transaction. No provider network calls occur in transactions.
"""
import os
import re
import secrets
from google.cloud import firestore
from firestore_auth import account_chain, ref
from firestore_devices import authenticated_device
from mac_commercial_preflight import verify_commercial_configuration
from mac_commercial_order_draft import draft_commercial_order
from mac_commercial_pix_binding import reserve_pix, bind_pix, _check_order
from mac_license_transition_preflight import MacTransitionError, PIX_PRICING, PixCostBlocked


class CommercialCheckoutRepository:
    def __init__(self, client):
        self.client = client

    def _run(self, action):
        if os.environ.get("IVEPLAY_COMMERCIAL_CHECKOUT_ENABLED") != "yes":
            raise MacTransitionError("Commercial checkout disabled")
        project, database = verify_commercial_configuration(os.environ, self.client)
        @firestore.transactional
        def apply(tx):
            marker = ref(self.client,"system","commercial_guard").get(transaction=tx).to_dict()
            synthetic = ref(self.client,"system","homologation_guard").get(transaction=tx)
            if marker != {"purpose":"iveplay-commercial","project":project,
                          "database":database,"synthetic_data_only":False} or synthetic.exists:
                raise MacTransitionError("Commercial guard changed")
            return action(tx)
        return apply(self.client.transaction())

    def _device(self, tx, ident, key):
        _, device = authenticated_device(self.client,tx,ident,key)
        return device

    def _rows(self, tx, oid, ident, key):
        if not isinstance(oid,str) or not re.fullmatch(r"[a-f0-9]{64}",oid):
            raise MacTransitionError("Invalid order")
        device = self._device(tx,ident,key)
        order_ref = ref(self.client,"commercial_mac_orders",oid)
        order = order_ref.get(transaction=tx).to_dict() or {}
        pending = ref(self.client,"commercial_mac_pending",ident).get(transaction=tx).to_dict()
        if (order.get("order_id") != oid or order.get("installation_id") != ident
                or order.get("seller_id") != device.get("owner_id")):
            raise MacTransitionError("Order unavailable")
        return order_ref,order,device,pending

    def _seller(self, tx, device, now):
        seller = device.get("owner_id")
        if not isinstance(seller,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",seller):
            raise MacTransitionError("Seller unavailable")
        chain = account_chain(self.client,tx,seller,now)
        if any(row.get("source") == "hosted_panel_sandbox_login" for row in chain.values()):
            raise MacTransitionError("Synthetic seller unavailable")
        account = chain[seller]
        wallet = ref(self.client,"commercial_wallets",seller).get(transaction=tx).to_dict() or {}
        credits = ref(self.client,"credit_wallets",seller).get(transaction=tx).to_dict() or {}
        if (wallet.get("seller_id") != seller or wallet.get("environment") != "production"
                or wallet.get("currency") != "BRL"
                or any(type(wallet.get(k)) is not int or wallet[k] < 0
                       for k in ("available_cents","reserved_cents","revision"))
                or credits.get("account_id") != seller or type(credits.get("balance")) is not int
                or credits["balance"] < 0):
            raise MacTransitionError("Seller wallets unavailable")
        until = credits.get("unlimited_until")
        if until is not None and (type(until) is not int or until < 0):
            raise MacTransitionError("Invalid credit wallet")
        if (account.get("role") not in ("super_admin","chef_master")
                and (until or 0) <= now and credits["balance"] < 1):
            raise MacTransitionError("Insufficient credits")
        return seller

    def _check_billing_owner(self, tx, seller):
        from billing_owner import is_founder_checkout
        lock = ref(self.client,"system","super_admin").get(transaction=tx).to_dict()
        if not is_founder_checkout(seller,lock):
            raise MacTransitionError("Independent billing required")

    def stage(self, ident, key, plan_months, *, now):
        oid = secrets.token_hex(32)
        def action(tx):
            device = self._device(tx,ident,key)
            seller = self._seller(tx,device,now)
            self._check_billing_owner(tx,seller)
            # Provisioned by an administrator in the commercial database;
            # never accept an Asaas customer ID supplied by the browser.
            customer = ref(self.client,"commercial_mac_customers",ident).get(transaction=tx).to_dict() or {}
            if (customer.get("installation_id") != ident or customer.get("seller_id") != seller
                    or customer.get("environment") != "production"):
                raise MacTransitionError("Commercial customer unavailable")
            pointer = ref(self.client,"commercial_mac_pending",ident)
            pending=pointer.get(transaction=tx).to_dict()
            if pending is not None:
                previous=pending.get("order_id") if isinstance(pending,dict) else None
                if (not isinstance(previous,str) or not re.fullmatch(r"[a-f0-9]{64}",previous)
                        or pending!={"order_id":previous}):
                    raise MacTransitionError("Existing order requires reconciliation")
                prior=ref(self.client,"commercial_mac_orders",previous).get(transaction=tx).to_dict() or {}
                if (prior.get("order_id")!=previous or prior.get("installation_id")!=ident
                        or prior.get("seller_id")!=seller or prior.get("customer_id")!=customer.get("customer_id")
                        or type(plan_months) is not int or prior.get("plan_months")!=plan_months
                        or prior.get("status") not in ("draft","charge_reserved","payment_bound")):
                    raise MacTransitionError("Existing order requires reconciliation")
                _check_order(prior,device,now)
                if prior["status"]=="payment_bound":
                    pid=prior.get("payment_id")
                    if (not isinstance(pid,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",pid)
                            or pid.startswith("pay_fixture_")
                            or ref(self.client,"commercial_mac_payment_index",pid).get(transaction=tx).to_dict()!=pending):
                        raise MacTransitionError("Existing payment requires reconciliation")
                return {"order_id":previous,"plan_months":prior["plan_months"],
                        "amount_cents":prior["amount_cents"],"status":prior["status"]}
            row = draft_commercial_order(order_id=oid,installation_id=ident,device=device,
                seller_id=seller,customer_id=customer.get("customer_id"),plan_months=plan_months,
                now=now,pending_order=pending,pricing_version=PIX_PRICING)
            tx.create(ref(self.client,"commercial_mac_orders",oid),row)
            tx.create(pointer,{"order_id":oid})
            return {"order_id":oid,"plan_months":row["plan_months"],"amount_cents":row["amount_cents"],"status":"draft"}
        return self._run(action)

    def reserve(self, oid, ident, key, *, now, due_date):
        def validate(tx):
            doc,order,device,pending = self._rows(tx,oid,ident,key)
            seller = self._seller(tx,device,now)
            self._check_billing_owner(tx,seller)
            customer = ref(self.client,"commercial_mac_customers",ident).get(transaction=tx).to_dict() or {}
            if (customer.get("installation_id") != ident or customer.get("seller_id") != seller
                    or customer.get("environment") != "production"
                    or customer.get("customer_id") != order.get("customer_id")):
                raise MacTransitionError("Commercial customer changed")
            if "provider_candidate_id" in order:
                raise MacTransitionError("Existing charge requires reconciliation")
            result = reserve_pix(order,device,pending,now=now,due_date=due_date)
            return doc,result,seller

        # Read-only preflight outside any transaction. No reservation on refusal.
        _,snapshot,verified_seller=self._run(validate)
        from founder_finance import check_cost
        try:
            from commercial_resellers import verify_before_reservation
            verify_before_reservation(verified_seller)
            check_cost(snapshot["provider_payload"]["customer"], due_date)
        except Exception:
            raise PixCostBlocked("PIX cost verification unavailable or over limit") from None

        def action(tx):
            doc,result,seller=validate(tx)
            if seller!=verified_seller or result["provider_payload"]!=snapshot["provider_payload"]:
                raise MacTransitionError("Commercial terms changed")
            tx.update(doc,result["order_update"])
            return result["provider_payload"]
        return self._run(action)

    def record_provider_id(self, oid, ident, key, *, payment_id):
        if (not isinstance(payment_id,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",payment_id)
                or payment_id.startswith("pay_fixture_")):
            raise MacTransitionError("Invalid payment ID")
        def action(tx):
            doc,order,_,pending = self._rows(tx,oid,ident,key)
            if (order.get("status") != "charge_reserved" or pending != {"order_id":oid}
                    or order.get("provider_candidate_id") not in (None,payment_id)):
                raise MacTransitionError("Payment reservation conflict")
            tx.update(doc,{"provider_candidate_id":payment_id})
        return self._run(action)

    def bind(self, oid, ident, key, *, payment, now):
        def action(tx):
            doc,order,device,pending = self._rows(tx,oid,ident,key)
            pid = order.get("provider_candidate_id")
            if not isinstance(pid,str) or not isinstance(payment,dict) or payment.get("id") != pid:
                raise MacTransitionError("Payment reservation conflict")
            index = ref(self.client,"commercial_mac_payment_index",pid)
            result = bind_pix(order,device,pending,payment,index.get(transaction=tx).to_dict(),now=now)
            tx.create(index,result["payment_index"])
            tx.update(doc,result["order_update"])
        return self._run(action)

    def read_reserved_candidate(self, oid, ident, key, *, now):
        def action(tx):
            _,order,device,pending=self._rows(tx,oid,ident,key)
            _check_order(order,device,now)
            pid=order.get("provider_candidate_id")
            if (order.get("status")!="charge_reserved" or pending!={"order_id":oid}
                    or (pid is not None and (not isinstance(pid,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",pid)
                    or pid.startswith("pay_fixture_")))):
                raise MacTransitionError("Reserved payment requires manual reconciliation")
            return pid
        return self._run(action)

    def read_reserved_reference(self, oid, ident, key, *, now):
        def action(tx):
            _,order,device,pending=self._rows(tx,oid,ident,key)
            _check_order(order,device,now)
            reserved=order.get("reserved_at")
            if (order.get("status")!="charge_reserved" or pending!={"order_id":oid}
                    or order.get("provider_candidate_id") is not None
                    or type(reserved) is not int or not order["created_at"]<=reserved<=now-60):
                raise MacTransitionError("Reserved payment requires manual reconciliation")
            return order,device,pending
        return self._run(action)

    def read_bound(self, oid, ident, key):
        def action(tx):
            _,order,device,pending = self._rows(tx,oid,ident,key)
            self._check_billing_owner(tx,order.get("seller_id"))
            pid = order.get("payment_id")
            if (order.get("status") != "payment_bound" or not isinstance(pid,str)
                    or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",pid)):
                raise MacTransitionError("Payment unavailable")
            index = ref(self.client,"commercial_mac_payment_index",pid).get(transaction=tx).to_dict()
            return order,device,pending,index
        return self._run(action)
