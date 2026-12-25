"""Include Mercado Pago scenarios in the commercial-only discovery job."""
def load_tests(loader, tests, pattern):
    if pattern == "test_*commercial*.py":
        tests.addTests(loader.loadTestsFromNames([
            "test_mp_order_notice", "test_mp_orders", "test_mp_activation"
        ]))
    return tests
