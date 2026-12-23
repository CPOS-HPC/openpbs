#include "mom_walltime.c"
#include <stdio.h>
#include <assert.h>

static resource_def defs[RESC_WALLTIME + 1];
resource_def *svr_resc_def = defs;
static resource used;
static attribute usage;

attribute *get_jattr(const job *j, int index) { return &usage; }
resource *find_resc_entry(const attribute *a, resource_def *d) { return &used; }
resource *add_resource_entry(attribute *a, resource_def *d) { abort(); }

int
main(void)
{
	job j = {0};
	pbs_task task = {0};
	CLEAR_HEAD(j.ji_tasks);
	CLEAR_LINK(task.ti_jobtask);
	append_link(&j.ji_tasks, &task.ti_jobtask, &task);
	task.ti_qs.ti_status = TI_STATE_RUNNING;
	task.ti_qs.ti_sid = getsid(0);
	assert(task.ti_qs.ti_sid > 1);
	j.ji_extended.ji_ext.ji_walltime_start = j.ji_qs.ji_stime = 10;
	used.rs_value.at_val.at_long = 40;
	time_now = 120;
	j.ji_extended.ji_ext.ji_walltime_saved = 100;
	recover_walltime(&j);
	assert(used.rs_value.at_val.at_long == 60);
	recover_walltime(&j);
	assert(used.rs_value.at_val.at_long == 60);
	j.ji_extended.ji_ext.ji_walltime_saved = 100;
	used.rs_value.at_flags |= ATR_VFLAG_HOOK;
	recover_walltime(&j);
	used.rs_value.at_flags &= ~ATR_VFLAG_HOOK;
	j.ji_extended.ji_ext.ji_walltime_saved = 100;
	task.ti_qs.ti_sid = 0;
	recover_walltime(&j);
	j.ji_extended.ji_ext.ji_walltime_saved = 100;
	task.ti_qs.ti_sid = getsid(0);
	j.ji_qs.ji_stime = 90;
	recover_walltime(&j);
	assert(used.rs_value.at_val.at_long == 60);
	puts("walltime passed");
}
