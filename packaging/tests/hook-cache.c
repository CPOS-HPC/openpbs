/* Exercise the production identity index and the pre-port linear scan with
 * the same mutable, unhashable Python objects and rendered resource values. */
#include <Python.h>
#include <stddef.h>
#include <sys/resource.h>
#include <time.h>
typedef struct attribute_def attribute_def;
#include "resource_cache.h"

static double
seconds(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return ts.tv_sec + ts.tv_nsec * 1e-9;
}

static pbs_resource_value *
linear(PyObject *key)
{
	for (pbs_resource_value *v = GET_NEXT(pbs_resource_value_list); v; v = GET_NEXT(v->all_rescs))
		if (v->py_resource == key)
			return v;
	return NULL;
}

static void
check_identity(void)
{
	pbs_resource_value items[2] = {0};
	PyObject *key = PyDict_New();
	for (int i = 0; i < 2; i++) {
		items[i].py_resource = key;
		CLEAR_LINK(items[i].all_rescs);
		cache_resource(&items[i]);
	}
	if (PyDict_SetItemString(key, "mem", Py_None) || cached_resource(key) != items)
		abort();
	PyDict_Clear(key);
	unlink_resource(items);
	if (cached_resource(key) != items + 1)
		abort();
	unlink_resource(items + 1);
	if (cached_resource(key) || GET_NEXT(pbs_resource_value_list) || Py_REFCNT(key) != 1)
		abort();
	Py_DECREF(key);
}

int
main(int argc, char **argv)
{
	if (argc != 4)
		return 2;
	int indexed = atoi(argv[1]), n = atoi(argv[2]), rounds = atoi(argv[3]);
	size_t bytes = indexed ? sizeof(pbs_resource_value) : offsetof(pbs_resource_value, by_identity);
	Py_Initialize();
	PyObject **keys = calloc(n, sizeof(*keys));
	CLEAR_HEAD(pbs_resource_value_list);
	double start = seconds(), construction = 0, lookup = 0;
	for (int r = 0; r < rounds; r++) {
		double t = seconds();
		for (int i = 0; i < n; i++) {
			pbs_resource_value *v = calloc(1, bytes);
			keys[i] = v->py_resource = PyDict_New();
			v->py_resource_str_value = PyUnicode_FromFormat("ncpus=%d,mem=256mb", i);
			CLEAR_HEAD(v->value_list);
			CLEAR_LINK(v->all_rescs);
			if (indexed)
				cache_resource(v);
			else
				append_link(&pbs_resource_value_list, &v->all_rescs, v);
		}
		construction += seconds() - t;
		t = seconds();
		for (int i = n - 1; i >= 0; i--) {
			pbs_resource_value *v = indexed ? cached_resource(keys[i]) : linear(keys[i]);
			if (!v || v->py_resource != keys[i] || !v->py_resource_str_value)
				abort();
		}
		lookup += seconds() - t;
		for (int i = 0; i < n; i++) {
			pbs_resource_value *v = GET_NEXT(pbs_resource_value_list);
			if (v->py_resource != keys[i])
				abort();
			if (indexed) {
				unlink_resource(v);
			} else
				delete_link(&v->all_rescs);
			Py_DECREF(v->py_resource);
			Py_DECREF(v->py_resource_str_value);
			free(v);
		}
	}
	struct rusage usage;
	getrusage(RUSAGE_SELF, &usage);
	printf("%s n=%d rounds=%d total=%.6f build=%.6f lookup=%.6f entries=%d bytes/entry=%zu peak_KiB=%ld\n",
	       indexed ? "index" : "list", n, rounds, seconds() - start, construction, lookup,
	       n * rounds, bytes, usage.ru_maxrss);
	free(keys);
	if (indexed) {
		check_identity();
		Py_Finalize();
		Py_Initialize();
		check_identity();
	}
	Py_Finalize();
}
