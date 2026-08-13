.PHONY: test generate-quick generate-1000 doctor prepare-quick run-quick

test:
	PYTHONPATH=src python3 -m unittest discover -s tests -v

generate-quick:
	PYTHONPATH=src python3 -m swiftbuildbench.cli generate --config configs/quick.json --output /tmp/swift-build-bench-quick --force

generate-1000:
	PYTHONPATH=src python3 -m swiftbuildbench.cli generate --config configs/paper-1000.json --output /tmp/swift-build-bench-1000 --force

doctor:
	PYTHONPATH=src python3 -m swiftbuildbench.cli doctor

prepare-quick:
	PYTHONPATH=src python3 -m swiftbuildbench.cli prepare --config configs/quick.json

run-quick:
	PYTHONPATH=src python3 -m swiftbuildbench.cli run --config configs/quick.json --output results
