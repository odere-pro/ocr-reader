export const COPY = {
  label: 'Copy',
  done: 'Copied',
  error: 'Select the text',
  errorLabel: 'Error',
};
export const EXTERNAL = '(opens in a new tab)';

export const TEXTS = {
  copy: COPY,
  externalHint: EXTERNAL,
  table: 'Table',
  footnotes: 'Footnotes',
  footnote: 'Footnote',
  back: 'Back to the text',
  done: 'Done:',
  open: 'Open:',
  added: 'Added',
  removed: 'Removed',
  headingLink: 'Link to {heading}',
};

export const SEARCH_ID = 'search';
export const SEARCH_TEXTS = {
  label: 'Search',
  fieldLabel: 'Search the site',
  closeLabel: 'Close the search',
  resultsLabel: 'Results',
  count: 'Results: {shown}',
  emptyText: 'Nothing matches. Try the name of a section, a command or an error code.',
  loadingText: 'Loading the search',
  hints: [
    { label: 'Move', keys: ['↑', '↓'] },
    { label: 'Open', keys: ['Enter'] },
    { label: 'Close', keys: ['Esc'] },
  ],
};
export const SEARCH_ERROR = 'The search did not load. Use the list of all documents.';
