const MIN_LENGTH = 8

// Keep in sync with validate_new_password in finanze/domain/user_login.py
const FORBIDDEN_CHARACTERS = /[\p{Cc}\p{Cf}\p{Cs}\p{Z}]/u

export type EncryptionKeyIssue = "characters" | "length"

export function getEncryptionKeyIssue(key: string): EncryptionKeyIssue | null {
  if (FORBIDDEN_CHARACTERS.test(key)) return "characters"
  if ([...key].length < MIN_LENGTH) return "length"
  return null
}
