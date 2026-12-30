/*
 * SPDX-FileCopyrightText: 2016-2025 Espressif Systems (Shanghai) CO LTD
 *
 * SPDX-License-Identifier: Apache-2.0
 */

#include <ctype.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

#include "unity.h"
#include "unity_test_runner.h"

#define UNITY_PRINT_TAB() UNITY_OUTPUT_CHAR('\t')

static test_desc_t *s_unity_tests_first = NULL;
static test_desc_t *s_unity_tests_last = NULL;

extern void unity_gcov_dump(void);

/* Leak checks in the upstream runner restart the chip. This target has no
 * equivalent, so a [leaks] case stops here instead of resetting.
 */
static void esp_restart(void)
{
	UnityPrint("reset is not supported");
	UNITY_PRINT_EOL();
	UNITY_OUTPUT_FLUSH();
	for (;;) {
	}
}

void unity_testcase_register(test_desc_t *desc)
{
	if (!s_unity_tests_first) {
		s_unity_tests_first = desc;
		s_unity_tests_last = desc;
		return;
	}

	s_unity_tests_last->next = desc;
	s_unity_tests_last = desc;
}

static void print_multiple_function_test_menu(const test_desc_t *test_ms)
{
	int i;

	UnityPrint(test_ms->name);
	UNITY_PRINT_EOL();
	for (i = 0; i < test_ms->test_fn_count; i++) {
		UNITY_PRINT_TAB();
		UnityPrint("(");
		UnityPrintNumberUnsigned(i + 1);
		UnityPrint(")");
		UNITY_PRINT_TAB();
		UnityPrint("\"");
		UnityPrint(test_ms->test_fn_name[i]);
		UnityPrint("\"");
		UNITY_PRINT_EOL();
	}
}

static void unity_default_test_run(UnityTestFunction Func, const char *FuncName, const int FuncLineNum)
{
	Unity.CurrentTestName = FuncName;
	Unity.CurrentTestLineNumber = (UNITY_LINE_TYPE)FuncLineNum;
	Unity.NumberOfTests++;
	if (TEST_PROTECT()) {
		setUp();
		Func();
	}
	if (TEST_PROTECT()) {
		tearDown();
	}
	UnityConcludeTest();
}

static int multiple_function_option(const test_desc_t *test_ms)
{
	int selection;
	char cmdline[256] = {0};

	print_multiple_function_test_menu(test_ms);
	while (strlen(cmdline) == 0) {
		unity_gets(cmdline, sizeof(cmdline));
		if (strlen(cmdline) == 0) {
			print_multiple_function_test_menu(test_ms);
		}
	}
	selection = atoi((const char *)cmdline) - 1;
	if (selection >= 0 && selection < test_ms->test_fn_count) {
		UnityPrint("Running stage ");
		UnityPrintNumber(selection + 1);
		UnityPrint("...");
		UNITY_PRINT_EOL();
		UNITY_OUTPUT_FLUSH();
		unity_default_test_run(test_ms->fn[selection], test_ms->name, test_ms->line);
	} else {
		UnityPrint("Invalid selection, your should input number 1-");
		UnityPrintNumber(test_ms->test_fn_count);
		UNITY_PRINT_EOL();
	}
	return selection;
}

static void unity_run_single_test(const test_desc_t *test)
{
	bool reset_after_test;
	bool multi_device;

	UnityPrint("Running ");
	UnityPrint(test->name);
	UnityPrint("...");
	UNITY_PRINT_EOL();
	UNITY_OUTPUT_FLUSH();

	Unity.TestFile = test->file;
	Unity.CurrentDetail1 = test->desc;
	reset_after_test = strstr(Unity.CurrentDetail1, "[leaks") != NULL;
	multi_device = strstr(Unity.CurrentDetail1, "[multi_device]") != NULL;
	if (test->test_fn_count == 1) {
		unity_default_test_run(test->fn[0], test->name, test->line);
	} else {
		int selection = multiple_function_option(test);

		if (reset_after_test && multi_device == false) {
			if (selection != (test->test_fn_count - 1)) {
				esp_restart();
			}
		}
	}

	if (reset_after_test) {
		UNITY_END();
		UnityPrint("Enter next test, or 'enter' to see menu");
		UNITY_PRINT_EOL();
		UNITY_OUTPUT_FLUSH();
		esp_restart();
	}
}

void unity_run_test_by_index(int index)
{
	const test_desc_t *test;

	for (test = s_unity_tests_first; test != NULL && index != 0; test = test->next, --index) {
	}
	if (test != NULL) {
		unity_run_single_test(test);
	}
}

static void unity_run_single_test_by_index_parse(const char *filter, int index_max)
{
	int test_index = strtol(filter, NULL, 10);

	if (test_index >= 1 && test_index <= index_max) {
		UNITY_EXEC_TIME_START();
		unity_run_test_by_index(test_index - 1);
		UNITY_EXEC_TIME_STOP();
		UnityPrint("Test ran in ");
		UnityPrintNumberUnsigned(UNITY_EXEC_TIME_MS());
		UnityPrint("ms");
		UNITY_PRINT_EOL();
		UNITY_OUTPUT_FLUSH();
	}
}

void unity_run_test_by_name(const char *name)
{
	const test_desc_t *test;

	for (test = s_unity_tests_first; test != NULL; test = test->next) {
		if (strcmp(test->name, name) == 0) {
			unity_run_single_test(test);
		}
	}
}

void unity_run_all_tests(void)
{
	const test_desc_t *test;

	for (test = s_unity_tests_first; test != NULL; test = test->next) {
		unity_run_single_test(test);
	}
}

void unity_run_tests_by_tag(const char *tag, bool invert)
{
	const test_desc_t *test;

	UnityPrint("Running tests ");
	if (invert) {
		UnityPrint("NOT ");
	}
	UnityPrint("matching '");
	UnityPrint(tag);
	UnityPrint("'...");
	UNITY_PRINT_EOL();

	for (test = s_unity_tests_first; test != NULL; test = test->next) {
		if ((strstr(test->desc, tag) != NULL) == !invert) {
			unity_run_single_test(test);
		}
	}
}

static void trim_trailing_space(char *str)
{
	char *end = str + strlen(str) - 1;

	while (end >= str && isspace((int)*end)) {
		*end = 0;
		--end;
	}
}

static int print_test_menu(void)
{
	int test_counter = 0;
	const test_desc_t *test;

	UNITY_PRINT_EOL();
	UNITY_PRINT_EOL();
	UnityPrint("Here's the test menu, pick your combo:");
	UNITY_PRINT_EOL();
	for (test = s_unity_tests_first; test != NULL; test = test->next, ++test_counter) {
		int i;

		UnityPrint("(");
		UnityPrintNumber(test_counter + 1);
		UnityPrint(")");
		UNITY_PRINT_TAB();
		UnityPrint("\"");
		UnityPrint(test->name);
		UnityPrint("\" ");
		UnityPrint(test->desc);
		UNITY_PRINT_EOL();

		if (test->test_fn_count > 1) {
			for (i = 0; i < test->test_fn_count; i++) {
				UNITY_PRINT_TAB();
				UnityPrint("(");
				UnityPrintNumber(i + 1);
				UnityPrint(")");
				UNITY_PRINT_TAB();
				UnityPrint("\"");
				UnityPrint(test->test_fn_name[i]);
				UnityPrint("\"");
				UNITY_PRINT_EOL();
			}
		}
	}
	UNITY_PRINT_EOL();
	UnityPrint("Enter test for running.");
	UNITY_PRINT_EOL();
	UNITY_OUTPUT_FLUSH();
	return test_counter;
}

int unity_get_test_count(void)
{
	int test_counter = 0;
	const test_desc_t *test;

	for (test = s_unity_tests_first; test != NULL; test = test->next) {
		++test_counter;
	}
	return test_counter;
}

void unity_run_menu(void)
{
	int test_count;

	UNITY_PRINT_EOL();
	UNITY_PRINT_EOL();
	UnityPrint("Press ENTER to see the list of tests.");
	UNITY_PRINT_EOL();
	test_count = unity_get_test_count();
	while (true) {
		char cmdline[256] = {0};

		while (strlen(cmdline) == 0) {
			unity_gets(cmdline, sizeof(cmdline));
			trim_trailing_space(cmdline);
			if (strlen(cmdline) == 0) {
				print_test_menu();
			}
		}

		if (cmdline[0] == '-') {
			UNITY_END();
			continue;
		}

		if (strcmp(cmdline, "@gcov") == 0) {
			unity_gcov_dump();
			UnityPrint("Enter next test, or 'enter' to see menu");
			UNITY_PRINT_EOL();
			UNITY_OUTPUT_FLUSH();
			continue;
		}

		UNITY_BEGIN();
		{
			size_t idx = 0;
			bool invert = false;

			if (cmdline[idx] == '!') {
				invert = true;
				++idx;
			}

			if (cmdline[idx] == '*') {
				unity_run_all_tests();
			} else if (cmdline[idx] == '[') {
				unity_run_tests_by_tag(cmdline + idx, invert);
			} else if (cmdline[idx] == '"') {
				char *end = strrchr(cmdline, '"');

				if (end > &cmdline[idx]) {
					*end = 0;
					unity_run_test_by_name(cmdline + idx + 1);
				}
			} else if (isdigit((unsigned char)cmdline[idx])) {
				unity_run_single_test_by_index_parse(cmdline + idx, test_count);
			}
		}
		UNITY_END();

		UnityPrint("Enter next test, or 'enter' to see menu");
		UNITY_PRINT_EOL();
		UNITY_OUTPUT_FLUSH();
	}
}

bool unity_get_test_info(int test_index, test_desc_t *out_info)
{
	const test_desc_t *test;

	if (test_index < 0) {
		return false;
	}
	for (test = s_unity_tests_first; test != NULL && test_index != 0; test = test->next, --test_index) {
	}
	if (test == NULL) {
		return false;
	}
	*out_info = *test;
	return true;
}
