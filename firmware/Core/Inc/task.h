#ifndef TASK_H
#define TASK_H
#include <stdint.h>

#define MAX_NUM_TASK  6

typedef struct {
  void (*callback)(void *);
  void *param;
  uint32_t delay;
  uint32_t period;
  uint32_t lastRunTime;
} Task;

Task *task_build(uint32_t delay, uint32_t period, void (*callback)(void *), void *param);
void task_run();

#ifdef UNIT_TEST
void unit_test_reset_task(void);
#endif

#endif //TASK_H
