import React from 'react'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { EmptyState, StatusBadge } from './components/ui/Primitives'

describe('UI Primitives', () => {
  it('renders honest empty state messages without fake values', () => {
    render(
      <MemoryRouter>
        <EmptyState
          title="No incident data available. Upload a valid incident signal to begin."
          description="Upload real logs or telemetry to start."
        />
      </MemoryRouter>,
    )
    expect(screen.getByText(/No incident data available/i)).toBeTruthy()
  })

  it('renders status badges consistently', () => {
    render(<StatusBadge status="awaiting_approval" />)
    expect(screen.getByText(/awaiting approval/i)).toBeTruthy()
  })
})
