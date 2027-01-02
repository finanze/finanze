// Keep in sync with validate_username in finanze/domain/user_login.py
const USERNAME_PATTERN = /^[a-zA-Z0-9_\-.$€#]{2,}$/

export const isValidUsername = (username: string): boolean =>
  USERNAME_PATTERN.test(username)
