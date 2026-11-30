#include "command.h"
#include <stdbool.h>
#include <string.h>
#include <stdio.h>
#include <ctype.h>

#define RX_BUFFER_LEN 32U
#define TERM_CHAR '\n'
#define DELIM " "
#define MAX_NUM_COMMANDS 24

static char rx_buffer[RX_BUFFER_LEN] = {0};
static uint8_t buffer_index = 0;
static char *last;
static char *token;
static uint8_t num_commands = 0;
static Command commands[MAX_NUM_COMMANDS];
static char prompt[] = "\n> ";
static char no_match[] = "Command not recognised.";
static char eol[] = "\n";
bool interactive = false;

void (*print_function)(char *str);

Command *cmd_get_list(void) {
  return commands;
}

int cmd_get_num_commands(void) {
  return num_commands;
}

void cmd_set_interactive(void *parameter) {
  interactive = true;
}

void cmd_unset_interactive(void *parameter) {
  interactive = false;
}

void cmd_print(char *buffer) {
  if (interactive) {
    print_function(buffer);
  }
}

void cmd_set_print_function(void (*function)(char*)) {
  print_function = function;
  cmd_print(prompt);
}

char *cmd_get_param() {
  return strtok_r(NULL, DELIM, &last); 
}

void cmd_clear_buffer() {
  for (int i = 0; i < RX_BUFFER_LEN; i++) {
    rx_buffer[i] = '\0';
  }
  buffer_index = 0;
  cmd_print(prompt);
}

void cmd_add(const char *command, void (*callback)(void *), void *parameter) {
  if (num_commands < MAX_NUM_COMMANDS) {
    strncpy(commands[num_commands].command, command, COMMAND_LEN);
    commands[num_commands].callback = callback;
    commands[num_commands].parameter = parameter;
    num_commands++;
  } else {
    // silently fail to add the command...
  }
}

void cmd_read_input(char *buffer, uint8_t len) {
  char inchar;
  bool matched = false;
  for (int i = 0; i < len; i++) {
    inchar = buffer[i];
    if (inchar == TERM_CHAR || buffer_index >= RX_BUFFER_LEN - 1) {
      cmd_print(eol);
      buffer_index = 0;
      token = strtok_r(rx_buffer, DELIM, &last);
      if (token == NULL) return;
      matched = false;
      for (int cmd = 0; cmd < num_commands; cmd++) {
        if (strncmp(token, commands[cmd].command, RX_BUFFER_LEN) == 0) {
          (*commands[cmd].callback)(commands[cmd].parameter);
          cmd_clear_buffer();
          buffer_index = 0;
          matched = true;
          break;
        }
      }
      if (matched == false) {
        //invalid command error handler
        cmd_print(no_match);
        cmd_clear_buffer();
      }
    } else if (isprint(inchar)) {
      cmd_print((char []){inchar, '\0'}); //echo printable characters
      rx_buffer[buffer_index] = inchar;
      buffer_index++;  
      rx_buffer[buffer_index] = '\0';

    } else if (inchar == '\b') {
      if (buffer_index > 0) {
        cmd_print("\b \b");
        rx_buffer[buffer_index] = '\0';
        buffer_index--;
      }
    }
  }
}

#ifdef UNIT_TEST
void unit_test_reset_command(void) {
  num_commands = 0;
  buffer_index = 0;
  interactive = false;
  last = NULL;
  token = NULL;
  for (int i = 0; i < RX_BUFFER_LEN; i++) {
    rx_buffer[i] = '\0';
  }
  print_function = NULL;
}
#endif
