import { ref, watchEffect } from 'vue'
import messages from '../shared/messages.json'

export const languages = { en: 'English', 'pt-BR': 'Português (Brasil)', es: 'Español' } as const
type Language = keyof typeof languages
const storageKey = 'vibegateway.language'
export function isLanguage(value: unknown): value is Language {
  return typeof value === 'string' && Object.hasOwn(languages, value)
}
const saved = localStorage.getItem(storageKey)
export const locale = ref<Language>(isLanguage(saved) ? saved : 'en')
watchEffect(() => { document.documentElement.lang = locale.value })
export function saveLanguage() {
  localStorage.setItem(storageKey, locale.value)
}

// The original Portuguese interface strings are the catalog keys.
export function t(key: keyof typeof messages): string {
  return locale.value === 'pt-BR' ? key : messages[key][locale.value === 'es' ? 1 : 0]
}
export function translatedError(message: string) {
  return Object.hasOwn(messages,message) ? t(message as keyof typeof messages) : message
}
