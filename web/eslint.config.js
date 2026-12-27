import js from '@eslint/js'
import parser from '@typescript-eslint/parser'
import hooks from 'eslint-plugin-react-hooks'

export default [
  { ignores: ['dist/**', 'node_modules/**'] },
  {
    files: ['src/**/*.{ts,tsx}', 'vite.config.ts'],
    languageOptions: { parser, sourceType: 'module', ecmaVersion: 'latest' },
    plugins: { 'react-hooks': hooks },
    rules: {
      ...js.configs.recommended.rules,
      // tsc owns global types, TS declarations and unused symbols.
      'no-undef': 'off',
      'no-unused-vars': 'off',
      'no-redeclare': 'off',
      'react-hooks/rules-of-hooks': 'error',
      'react-hooks/exhaustive-deps': 'warn',
    },
  },
]
