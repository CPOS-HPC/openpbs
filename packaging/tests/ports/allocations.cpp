#include "misc.cpp"
#include <cassert>
#include <chrono>

static char message[LOG_BUF_SIZE];
static std::string job_name;

void
do_log_eventf(int event, int objclass, int severity, const char *name, const char *format, va_list args)
{
	job_name = name;
	vsnprintf(message, sizeof(message), format, args);
}

int
main()
{
	log_allocation(PBSEVENT_DEBUG, LOG_DEBUG, "1.test", "Job is a top job", "calendar prediction", "(a)");
	assert(job_name == "1.test" && strstr(message, "calendar prediction exec_vnode=(a)"));
	log_allocation(PBSEVENT_SCHED, LOG_INFO, "2[3].test", "Job run", "scheduler decision", "(b)");
	assert(job_name == "2[3].test" && strstr(message, "scheduler decision exec_vnode=(b)"));
	log_allocation(PBSEVENT_SCHED, LOG_INFO, "2[3].test", "Job run", "scheduler decision", "(c)");
	assert(strstr(message, "exec_vnode=(c)"));
	log_allocation(PBSEVENT_SCHED, LOG_INFO, "3.test", "Job run", "scheduler decision", nullptr);
	assert(strstr(message, "<unavailable>"));
	std::string large(100000, 'x');
	log_allocation(PBSEVENT_SCHED, LOG_INFO, "4.test", "Job run", "scheduler decision", large.c_str());
	assert(strlen(message) < 1100 && strstr(message, "[truncated]"));
	auto start = std::chrono::steady_clock::now();
	for (int i = 0; i < 100000; i++)
		log_allocation(PBSEVENT_SCHED, LOG_INFO, "5.test", "Job run", "scheduler decision", "(a:ncpus=2)");
	auto elapsed = std::chrono::steady_clock::now() - start;
	printf("allocation logs passed, 100000 formats in %.3f ms\n",
	       std::chrono::duration<double, std::milli>(elapsed).count());
}
