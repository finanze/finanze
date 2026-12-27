import { describe, expect, it } from "vitest"
import { getEncryptionKeyIssue } from "@/utils/encryptionKey"

describe("getEncryptionKeyIssue", () => {
  it.each([
    "Password123!",
    '®h-R-:Ç9>"µËr#»]',
    "contraseñaLarga",
    "парольдлинный",
    "密码密码密码密码",
    "🔑🔑🔑🔑🔑🔑🔑🔑",
    "Password1';--",
  ])("accepts %s", key => {
    expect(getEncryptionKeyIssue(key)).toBeNull()
  })

  it.each(["", "short", "ñññññññ", "🔑🔑🔑🔑"])(
    "reports the length of %j",
    key => {
      expect(getEncryptionKeyIssue(key)).toBe("length")
    },
  )

  it.each([
    " ",
    "\t",
    "\n",
    "\0",
    "\x7f",
    "\u00a0",
    "\u00ad",
    "\u200b",
    "\u200d",
    "\u2028",
    "\u3000",
    "\ufeff",
    "\ud800",
  ])("reports the invalid character %j", character => {
    expect(getEncryptionKeyIssue(`${character}password`)).toBe("characters")
    expect(getEncryptionKeyIssue(`pass${character}word`)).toBe("characters")
    expect(getEncryptionKeyIssue(`password${character}`)).toBe("characters")
    expect(getEncryptionKeyIssue(character)).toBe("characters")
  })
})
