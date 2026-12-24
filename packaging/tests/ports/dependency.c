#include "req_register.c"

int
main(void)
{
	char reason[LOG_BUF_SIZE];
	char text[LOG_BUF_SIZE * 2];
	char parent[PBS_MAXSVRJOBID + 1];
	memset(parent, '1', sizeof(parent) - 1);
	parent[sizeof(parent) - 1] = 0;
	memset(text, 'a', sizeof(text));
	text[sizeof(text) - 1] = 0;
	dependency_reason(reason, sizeof(reason), parent, PBSE_JOB_MOVED, text);
	assert(strlen(reason) == sizeof(reason) - 1);
	assert(strstr(reason, parent) == reason + strlen(msg_regrej));
	dependency_reason(reason, sizeof(reason), "42.remote", PBSE_JOB_MOVED, "moved");
	assert(!strcmp(reason, "Dependency request for job rejected by 42.remote moved"));
	dependency_reason(reason, sizeof(reason), "42.remote", PBSE_HISTJOBID, text);
	assert(!strcmp(reason, "42.remote Job has finished, dependency satisfied"));
	dependency_reason(reason, sizeof(reason), "42.remote", PBSE_HISTDEPEND, text);
	assert(!strcmp(reason, "42.remote Finished job did not satisfy dependency"));
	dependency_reason(reason, sizeof(reason), "42.remote", PBSE_SYSTEM, NULL);
	assert(!strcmp(reason, "Dependency request for job rejected by 42.remote"));
	job moved = {0};
	struct depend_job target = {0};
	strcpy(moved.ji_qs.ji_jobid, "42.remote");
	strcpy(moved.ji_qs.ji_destin, "batch@remote.example");
	assert(moved_parent(&target, &moved));
	assert(!strcmp(target.dc_child, "42.remote") && !strcmp(target.dc_svr, "remote.example"));
	strcpy(moved.ji_qs.ji_destin, "batch@");
	assert(!moved_parent(&target, &moved));
	strcpy(moved.ji_qs.ji_destin, "batch");
	assert(!moved_parent(&target, &moved));
	puts("dependency reasons passed");
}
