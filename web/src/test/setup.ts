import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

afterEach(() => {
  cleanup()
  // Folded lists are kept in the browser (decision 0051); every test starts with open ones.
  localStorage.clear()
})
