import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import App from './App'

describe('App', () => {
  it('renders the product name', () => {
    render(<App />)

    expect(screen.getByRole('heading', { level: 1, name: 'Cooking Assistant' })).toBeInTheDocument()
  })

  it('shows the engineering status panel', () => {
    render(<App />)

    expect(screen.getByRole('heading', { name: '当前状态' })).toBeInTheDocument()
    expect(screen.getByText(/GET \/health/)).toBeInTheDocument()
  })
})
