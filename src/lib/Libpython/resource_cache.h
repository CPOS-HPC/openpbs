/*
 * Copyright (C) 1994-2021 Altair Engineering, Inc.
 * For more information, contact Altair at www.altair.com.
 *
 * This file is part of both the OpenPBS software ("OpenPBS")
 * and the PBS Professional ("PBS Pro") software.
 *
 * Open Source License Information:
 *
 * OpenPBS is free software. You can redistribute it and/or modify it under
 * the terms of the GNU Affero General Public License as published by the
 * Free Software Foundation, either version 3 of the License, or (at your
 * option) any later version.
 *
 * OpenPBS is distributed in the hope that it will be useful, but WITHOUT
 * ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or
 * FITNESS FOR A PARTICULAR PURPOSE.  See the GNU Affero General Public
 * License for more details.
 *
 * You should have received a copy of the GNU Affero General Public License
 * along with this program.  If not, see <http://www.gnu.org/licenses/>.
 *
 * Commercial License Information:
 *
 * PBS Pro is commercially licensed software that shares a common core with
 * the OpenPBS software.  For a copy of the commercial license terms and
 * conditions, go to: (http://www.pbspro.com/agreement.html) or contact the
 * Altair Legal Department.
 *
 * Altair's dual-license business model allows companies, individuals, and
 * organizations to create proprietary derivative works of OpenPBS and
 * distribute them - whether embedded or bundled with other software -
 * under a commercial license agreement.
 *
 * Use of Altair's trademarks, including but not limited to "PBS™",
 * "OpenPBS®", "PBS Professional®", and "PBS Pro™" and Altair's logos is
 * subject to Altair's trademark licensing policies.
 */
#ifndef PBS_RESOURCE_CACHE_H
#define PBS_RESOURCE_CACHE_H
#include <stdint.h>
#include "list_link.h"

/* Each entry owns its Python resource, rendered string and ordered values. */
typedef struct _pbs_resource_value {
	PyObject *py_resource;
	PyObject *py_resource_str_value;
	attribute_def *attr_def_p; /* corresponding resource definition */
	pbs_list_head value_list;  /* resource values to set */
	pbs_list_link all_rescs;
	pbs_list_link by_identity;
} pbs_resource_value;

static pbs_list_head pbs_resource_value_list;

/* The original list owns entries in insertion order. The non-owning index
 * uses object identity, never Python equality/hash (resources are mutable).
 * Appending also preserves first-match semantics for repeated identities. */
enum { RESOURCE_BUCKETS = 2048 };
static pbs_list_head resource_buckets[RESOURCE_BUCKETS];

static inline pbs_list_head *
resource_bucket(PyObject *key)
{
	uintptr_t bits = (uintptr_t) key >> 3;
	return &resource_buckets[(bits ^ (bits >> 11)) % RESOURCE_BUCKETS];
}

static inline void
cache_resource(pbs_resource_value *value)
{
	pbs_list_head *bucket = resource_bucket(value->py_resource);
	if (!bucket->ll_next)
		CLEAR_HEAD((*bucket));
	CLEAR_LINK(value->by_identity);
	append_link(bucket, &value->by_identity, value);
	append_link(&pbs_resource_value_list, &value->all_rescs, value);
}

static inline pbs_resource_value *
cached_resource(PyObject *key)
{
	pbs_list_head *bucket = resource_bucket(key);
	if (!key || !bucket->ll_next)
		return NULL;
	for (pbs_resource_value *v = GET_NEXT((*bucket)); v; v = GET_NEXT(v->by_identity))
		if (v->py_resource == key)
			return v;
	return NULL;
}

static inline void
unlink_resource(pbs_resource_value *value)
{
	delete_link(&value->by_identity);
	delete_link(&value->all_rescs);
}
#endif
