import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api/client'
import { SESSION_KEY } from '../auth/session'
import { Alert, Button, Card, TextField } from '../components/ui'

export function TotpVerifyPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [value, setValue] = useState('')
  const [useRecovery, setUseRecovery] = useState(false)
  const verify = useMutation({
    mutationFn: () => api.verifyTotp(useRecovery ? { recovery_code: value } : { code: value }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: SESSION_KEY, refetchType: 'all' })
      await navigate('/', { replace: true })
    },
  })

  return (
    <Card title="Zweiter Faktor">
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          verify.mutate()
        }}
      >
        <TextField
          label={useRecovery ? 'Wiederherstellungscode' : 'Code aus der App'}
          inputMode={useRecovery ? 'text' : 'numeric'}
          autoComplete="one-time-code"
          value={value}
          onChange={setValue}
        />
        {verify.isError && <Alert>{verify.error.message}</Alert>}
        <Button type="submit" disabled={verify.isPending}>
          Anmelden
        </Button>
        <button
          type="button"
          className="w-full text-sm text-slate-600 underline"
          onClick={() => {
            setUseRecovery(!useRecovery)
            setValue('')
          }}
        >
          {useRecovery ? 'Code aus der App verwenden' : 'Wiederherstellungscode verwenden'}
        </button>
      </form>
    </Card>
  )
}
