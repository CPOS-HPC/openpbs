/* Server startup is single threaded. These counters cover one job search. */
#ifndef PBS_RECOVERY_METRICS_H
#define PBS_RECOVERY_METRICS_H

#include <errno.h>
#include <time.h>

typedef unsigned long long recovery_ns;

struct recovery_metrics {
	int active;
	int clock_failed;
	unsigned long rows;
	unsigned long decode_failures;
	unsigned long init_failures;
	unsigned long resolves;
	unsigned long resolve_failures;
	recovery_ns start;
	recovery_ns callbacks;
	recovery_ns reconstruct;
	recovery_ns enqueue;
	recovery_ns resolve;
};

extern struct recovery_metrics job_recovery;

/* Instrumentation must not change the error seen by a caller. */
static inline recovery_ns
recovery_now(void)
{
	struct timespec ts;
	int saved_errno = errno;
	int rc = clock_gettime(CLOCK_MONOTONIC, &ts);

	errno = saved_errno;
	if (rc != 0) {
		job_recovery.clock_failed = 1;
		return 0;
	}
	return ts.tv_sec * 1000000000ULL + ts.tv_nsec;
}
#endif
