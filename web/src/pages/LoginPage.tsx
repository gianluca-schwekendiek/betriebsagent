import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api/client'
import { SESSION_KEY, pathForStage } from '../auth/session'
import { Alert, Button, Card, TextField } from '../components/ui'

export function LoginPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const login = useMutation({
    mutationFn: () => api.login(email, password),
    onSuccess: async (result) => {
      // refetchType 'all': the session query is inactive here and would otherwise stay stale.
      await queryClient.invalidateQueries({ queryKey: SESSION_KEY, refetchType: 'all' })
      await navigate(pathForStage(result.stage), { replace: true })
    },
  })

  return (
    <Card title="Anmelden">
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          login.mutate()
        }}
      >
        <TextField label="E-Mail" type="email" autoComplete="username" value={email} onChange={setEmail} />
        <TextField
          label="Passwort"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={setPassword}
        />
        {login.isError && <Alert>{login.error.message}</Alert>}
        <Button type="submit" disabled={login.isPending}>
          Anmelden
        </Button>
      </form>
    </Card>
  )
}
