.DEFAULT_GOAL := all
.NOTPARALLEL:
.PHONY: all check builddeps source srpm rpm verify rebuild clean smoke compare
export RELEASE JOBS SLIM OFFICIAL ENGINE
all: rpm
	@scripts/run.sh verify
check source srpm rpm verify rebuild clean compare:
	@scripts/run.sh $@
builddeps:
	@scripts/builddeps.sh
smoke:
	@tests/smoke-test.sh
