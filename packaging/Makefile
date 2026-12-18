.DEFAULT_GOAL := all
.NOTPARALLEL:
.PHONY: all check version check-version builddeps source srpm rpm verify bundle rebuild clean smoke compare
export PROFILE RELEASE JOBS SLIM OFFICIAL ENGINE
all: rpm
	@scripts/run.sh verify
check version check-version source srpm rpm verify bundle rebuild clean compare:
	@scripts/run.sh $@
builddeps:
	@scripts/builddeps.sh
smoke:
	@tests/smoke-test.sh
