#!/bin/bash

# Validate if the locale is supported
function validate_locale {
  local locale=$1
  local name

  case "$locale" in
    "es") name="spanish";;
    "pt") name="portuguese";;
    "ru") name="russian";;
    *) echo "Invalid locale. Valid locales are: es, pt, ru"; exit 1;;
  esac

  echo "$name"
}
