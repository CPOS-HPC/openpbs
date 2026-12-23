/* Exercise the real reply paths without connecting a client or a server. */
#include "req_delete.c"
#include <assert.h>

int
main(void)
{
	struct batch_request request = {0};
	struct rq_deletejoblist *list = &request.rq_ind.rq_deletejoblist;
	struct batch_reply *reply = &request.rq_reply;
	void **idx = &reply->brp_un.brp_deletejoblist.undeleted_job_idx;
	request.rq_type = PBS_BATCH_DeleteJobList;
	list->rq_count = 4;
	*idx = pbs_idx_create(0, 0);
	assert(pbs_idx_insert(*idx, "1.test", NULL) == PBS_IDX_RET_OK);
	assert(pbs_idx_insert(*idx, "2[].test", NULL) == PBS_IDX_RET_OK);
	assert(!update_deljob_rply(&request, "1.test", 0));
	list->jobid_to_resume++;
	assert(!delete_pending_arrayjobs(&request));
	assert(*idx && pbs_idx_is_empty(*idx));
	list->jobid_to_resume++;
	assert(!update_deljob_rply(&request, "3.test", PBSE_UNKJOBID));
	list->jobid_to_resume++;
	list->rq_paused = true;
	assert(!delete_pending_arrayjobs(&request));
	list->rq_paused = false;
	assert(update_deljob_rply(&request, "4.test", PBSE_UNKJOBID));
	assert(!*idx && reply->brp_count == 2);
	for (int i = 4; i >= 3; i--) {
		struct batch_deljob_status *s = reply->brp_un.brp_deletejoblist.brp_delstatc;
		assert(s && s->code == PBSE_UNKJOBID && s->name[0] == '0' + i);
		reply->brp_un.brp_deletejoblist.brp_delstatc = s->next;
		free(s->name);
		free(s);
	}
	*idx = pbs_idx_create(0, 0);
	assert(pbs_idx_insert(*idx, "5.test", NULL) == PBS_IDX_RET_OK);
	assert(!delete_pending_arrayjobs(&request));
	assert(update_deljob_rply(&request, "5.test", 0));
	assert(!*idx);
	puts("batch deletion passed");
}
