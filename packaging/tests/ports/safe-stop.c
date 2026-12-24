/* No daemon startup, signal delivery or real timer waits. */
#define main unused_mom_main
#define clock_gettime test_clock_gettime
#include "mom_main.c"
#undef main
#include <assert.h>

static time_t tick = 1;
static int running = 1;
char *msg_daemonname = "test";
int test_clock_gettime(clockid_t id, struct timespec *now)
{
	assert(id == CLOCK_MONOTONIC);
	now->tv_sec = tick;
	return 0;
}
int check_job_substate(const job *j, int substate)
{
	return running && substate == JOB_SUBSTATE_RUNNING;
}
void log_event(int type, int objclass, int severity, const char *name, const char *text) {}

int
main(void)
{
	job j = {0};
	CLEAR_HEAD(svr_newjobs);
	CLEAR_HEAD(svr_alljobs);
	CLEAR_LINK(j.ji_alljobs);
	append_link(&svr_alljobs, &j.ji_alljobs, &j);
	j.ji_numnodes = 2;
	j.ji_qs.ji_svrflags = JOB_SVFLG_HERE;
	j.ji_walltime_stamp = 1;
	assert(!safe_stop_ready());
	toggle_safe_stop(SIGUSR1);
	assert(!safe_stop_ready());
	toggle_safe_stop(SIGUSR1);
	assert(!safe_stop_ready());
	toggle_safe_stop(SIGUSR1);
	assert(!safe_stop_ready());
	tick += 300;
	assert(!safe_stop_ready() && !stop_requested);
	toggle_safe_stop(SIGUSR1);
	assert(!safe_stop_ready());
	j.ji_numnodes = 1;
	running = 0;
	assert(!safe_stop_ready());
	running = 1;
	assert(safe_stop_ready() && !kill_jobs_on_exit);
	puts("safe stop passed");
}
