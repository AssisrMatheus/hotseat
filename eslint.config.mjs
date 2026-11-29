// Mirrors the key settings of @perimetre/eslint-config-base, which lives on GitHub Packages
// and needs an org token (AGENTS.md → "Where this project departs from the toolkit").
import eslint from '@eslint/js';
import globals from 'globals';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  {
    ignores: [
      'dist/',
      'node_modules/',
      '**/*.d.ts',
      'py_modules/',
      'tests/',
      'src/paraglide/'
    ]
  },
  eslint.configs.recommended,
  ...tseslint.configs.strictTypeChecked,
  ...tseslint.configs.stylisticTypeChecked,
  {
    languageOptions: {
      globals: { ...globals.browser },
      parserOptions: {
        projectService: { allowDefaultProject: ['*.mjs', '*.js'] },
        tsconfigRootDir: import.meta.dirname
      }
    },
    rules: {
      '@typescript-eslint/consistent-type-definitions': ['error', 'type'],
      '@typescript-eslint/consistent-type-imports': [
        'error',
        { fixStyle: 'inline-type-imports' }
      ],
      'no-restricted-syntax': [
        'error',
        {
          message:
            'Errors are values without an `ok` key; never return `{ ok: false }` (AGENTS.md → Errors are values).',
          selector: 'Property[key.name="ok"][value.value=false]'
        },
        {
          message: 'No enums; use an `as const` object or a literal union.',
          selector: 'TSEnumDeclaration'
        }
      ]
    }
  },
  {
    files: ['**/*.mjs', '**/*.js'],
    ...tseslint.configs.disableTypeChecked,
    languageOptions: { globals: { ...globals.node } }
  }
);
