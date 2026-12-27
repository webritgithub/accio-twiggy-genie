
import { useEffect, useState } from 'react'
import {
  Utensils,
  Eye,
  EyeOff,
  Sparkles,
  LogOut,
  LoaderCircle,
  ArrowRight,
  Settings2,
} from 'lucide-react'
import twiggyMascot from './images/twiggy_boy.png'
import ProfileSetup from './pages/ProfileSetup'
import Dashboard from './pages/Dashboard'
import './App.css'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

function App() {
  const [mode, setMode] = useState('login')
  const [userId, setUserId] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)

  const [token, setToken] = useState(
    () => localStorage.getItem('twiggy_access_token') || ''
  )
  const [authenticatedUser, setAuthenticatedUser] = useState('')

  const [profile, setProfile] = useState(null)
  const [profileStatus, setProfileStatus] = useState('loading')
  const [profileReloadKey, setProfileReloadKey] = useState(0)
  const [isEditingProfile, setIsEditingProfile] = useState(false)

  const [loading, setLoading] = useState(false)
  const [checkingSession, setCheckingSession] = useState(true)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  // Verify an existing login session.
  useEffect(() => {
    let active = true

    async function verifySession() {
      if (!token) {
        setCheckingSession(false)
        return
      }

      try {
        const response = await fetch(`${API_BASE_URL}/auth/me`, {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        })

        if (!response.ok) {
          throw new Error('Session expired. Please log in again.')
        }

        const data = await response.json()

        if (active) {
          setAuthenticatedUser(data.user_id)
        }
      } catch {
        localStorage.removeItem('twiggy_access_token')

        if (active) {
          setToken('')
          setAuthenticatedUser('')
          setProfile(null)
          setIsEditingProfile(false)
        }
      } finally {
        if (active) {
          setCheckingSession(false)
        }
      }
    }

    verifySession()

    return () => {
      active = false
    }
  }, [token])

  // Load the signed-in user's saved food preferences.
  useEffect(() => {
    let active = true

    async function loadProfile() {
      if (!token || !authenticatedUser) {
        return
      }

      setProfileStatus('loading')

      try {
        const response = await fetch(
          `${API_BASE_URL}/profiles/${encodeURIComponent(authenticatedUser)}`,
          {
            headers: {
              Authorization: `Bearer ${token}`,
            },
          }
        )

        if (response.status === 404) {
          if (active) {
            setProfile(null)
            setProfileStatus('missing')
          }
          return
        }

        if (!response.ok) {
          throw new Error('Unable to load your food preferences.')
        }

        const data = await response.json()

        if (active) {
          setProfile(data)
          setProfileStatus('complete')
        }
      } catch {
        if (active) {
          setProfileStatus('error')
        }
      }
    }

    loadProfile()

    return () => {
      active = false
    }
  }, [token, authenticatedUser, profileReloadKey])

  // Login or register.
  async function handleSubmit(event) {
    event.preventDefault()

    setError('')
    setSuccess('')
    setLoading(true)

    const endpoint =
      mode === 'register' ? '/auth/register' : '/auth/login'

    try {
      const response = await fetch(`${API_BASE_URL}${endpoint}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          user_id: userId.trim(),
          password,
        }),
      })

      const data = await response.json()

      if (!response.ok) {
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : 'Something went wrong. Please try again.'
        )
      }

      if (mode === 'register') {
        setSuccess('Account created successfully. You can now sign in.')
        setMode('login')
        setPassword('')
      } else {
        localStorage.setItem('twiggy_access_token', data.access_token)
        setProfile(null)
        setProfileStatus('loading')
        setIsEditingProfile(false)
        setToken(data.access_token)
        setAuthenticatedUser(data.user_id)
        setPassword('')
      }
    } catch (err) {
      setError(
        err.message === 'Failed to fetch'
          ? 'Cannot connect to the server. Please check that the backend is running.'
          : err.message
      )
    } finally {
      setLoading(false)
    }
  }

  // Handle successful profile creation or update.
  function handleProfileComplete(savedProfile) {
    setProfile(savedProfile)
    setProfileStatus('complete')
    setIsEditingProfile(false)
  }

  // Cancel profile editing.
  function handleCancelProfileEdit() {
    setIsEditingProfile(false)
  }

  // Sign out.
  async function handleLogout() {
    const currentToken = token

    try {
      await fetch(`${API_BASE_URL}/auth/logout`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${currentToken}`,
        },
      })
    } catch {
      // Clear the local session even if the server is unreachable.
    }

    localStorage.removeItem('twiggy_access_token')

    setToken('')
    setAuthenticatedUser('')
    setProfile(null)
    setProfileStatus('loading')
    setIsEditingProfile(false)
    setUserId('')
    setPassword('')
    setMode('login')
    setError('')
    setSuccess('')
  }

  // Initial session verification.
  if (checkingSession) {
    return (
      <main className="loading-screen">
        <LoaderCircle className="spinner" size={32} />
        <p>Preparing your Twiggy experience...</p>
      </main>
    )
  }

  // Check the saved profile after authentication.
  if (authenticatedUser && profileStatus === 'loading') {
    return (
      <main className="loading-screen">
        <LoaderCircle className="spinner" size={32} />
        <p>Loading your food preferences...</p>
      </main>
    )
  }

  // Show profile setup if this user has not created a profile.
  if (authenticatedUser && profileStatus === 'missing') {
    return (
      <ProfileSetup
        token={token}
        userId={authenticatedUser}
        onComplete={handleProfileComplete}
      />
    )
  }

  // Show profile editing when requested from the dashboard.
  if (
    authenticatedUser &&
    profileStatus === 'complete' &&
    isEditingProfile
  ) {
    return (
      <ProfileSetup
        token={token}
        userId={authenticatedUser}
        profile={profile}
        isEditing={true}
        onComplete={handleProfileComplete}
        onCancel={handleCancelProfileEdit}
      />
    )
  }

  // Show an error if the profile could not be loaded.
  if (authenticatedUser && profileStatus === 'error') {
    return (
      <main className="loading-screen">
        <p>We couldn't load your food preferences.</p>

        <button
          className="submit-button"
          onClick={() => setProfileReloadKey((previous) => previous + 1)}
        >
          Try again
        </button>

        <button
          className="logout-button"
          onClick={handleLogout}
        >
          <LogOut size={17} />
          Sign out
        </button>
      </main>
    )
  }

  // Main dashboard.
if (authenticatedUser && profileStatus === 'complete') {
  return (
    <Dashboard
      userId={authenticatedUser}
      token={token}
      profile={profile}
      onEditProfile={() => setIsEditingProfile(true)}
      onLogout={handleLogout}
    />
  )
}

  // Login and registration page.
  return (
    <main className="auth-page">
      <section className="auth-layout">

        {/* LEFT: Branding and introduction */}
        <div className="hero-panel">
          <div className="brand">
            <div className="brand-icon">
              <Utensils size={22} />
            </div>
            <span>Twiggy Genie</span>
          </div>

          <div className="hero-content">
            <div className="hero-badge">
              <Sparkles size={15} />
              AI-POWERED FOOD DISCOVERY
            </div>

            <h1>
              Your cravings,
              <br />
              <span>our command.</span>
            </h1>

            <p>
              Discover restaurants, explore menus and manage your
              food orders effortlessly with Twiggy Genie.
            </p>

            <div className="hero-features">
              <div>
                <span className="feature-number">01</span>
                <span>Discover restaurants</span>
              </div>
              <div>
                <span className="feature-number">02</span>
                <span>Find your perfect meal</span>
              </div>
              <div>
                <span className="feature-number">03</span>
                <span>Order with your Genie</span>
              </div>
            </div>
          </div>

          <p className="hero-footer">
            Powered by Groq AI + Model Context Protocol
          </p>
        </div>

        {/* CENTRE: Twiggy delivery mascot */}
        <div className="mascot-panel">
          <div className="mascot-glow" />

          <img
            src={twiggyMascot}
            alt="Twiggy Genie delivery mascot"
            className="mascot-image"
          />
        </div>

        {/* RIGHT: Login and registration */}
        <div className="form-panel">
          <div className="form-container">
            <div className="mobile-brand brand">
              <div className="brand-icon">
                <Utensils size={22} />
              </div>
              <span>Twiggy Genie</span>
            </div>

            <div className="form-heading">
              <p className="eyebrow">
                {mode === 'login' ? 'WELCOME BACK' : 'GET STARTED'}
              </p>

              <h2>
                {mode === 'login'
                  ? 'Sign in to Twiggy'
                  : 'Create your account'}
              </h2>

              <p>
                {mode === 'login'
                  ? 'Enter your details to continue your food journey.'
                  : 'Join Twiggy Genie and discover a smarter way to order.'}
              </p>
            </div>

            <form onSubmit={handleSubmit}>
              <label htmlFor="userId">User ID</label>

              <input
                id="userId"
                type="text"
                placeholder="Enter your user ID"
                value={userId}
                onChange={(event) => setUserId(event.target.value)}
                maxLength={100}
                autoComplete="username"
                required
              />

              <label htmlFor="password">Password</label>

              <div className="password-wrapper">
                <input
                  id="password"
                  type={showPassword ? 'text' : 'password'}
                  placeholder="Enter your password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  minLength={mode === 'register' ? 12 : 1}
                  maxLength={128}
                  autoComplete={
                    mode === 'register'
                      ? 'new-password'
                      : 'current-password'
                  }
                  required
                />

                <button
                  type="button"
                  className="password-toggle"
                  onClick={() => setShowPassword(!showPassword)}
                  aria-label={
                    showPassword ? 'Hide password' : 'Show password'
                  }
                >
                  {showPassword ? (
                    <EyeOff size={19} />
                  ) : (
                    <Eye size={19} />
                  )}
                </button>
              </div>

              {mode === 'register' && (
                <p className="input-hint">
                  Your password must contain at least 12 characters.
                </p>
              )}

              {error && (
                <div className="message error-message" role="alert">
                  {error}
                </div>
              )}

              {success && (
                <div className="message success-message" role="status">
                  {success}
                </div>
              )}

              <button
                type="submit"
                className="submit-button"
                disabled={loading}
              >
                {loading ? (
                  <>
                    <LoaderCircle className="spinner" size={19} />
                    Please wait...
                  </>
                ) : (
                  <>
                    {mode === 'login' ? 'Sign in' : 'Create account'}
                    <ArrowRight size={19} />
                  </>
                )}
              </button>
            </form>

            <div className="form-switch">
              {mode === 'login' ? (
                <>
                  Don't have an account?{' '}
                  <button
                    onClick={() => {
                      setMode('register')
                      setError('')
                      setSuccess('')
                    }}
                  >
                    Create account
                  </button>
                </>
              ) : (
                <>
                  Already have an account?{' '}
                  <button
                    onClick={() => {
                      setMode('login')
                      setError('')
                      setSuccess('')
                    }}
                  >
                    Sign in
                  </button>
                </>
              )}
            </div>

            <div className="security-note">
              <span className="security-dot" />
              Secure authentication for your personal food journey
            </div>
          </div>
        </div>

      </section>
    </main>
  )
}

export default App
