
import { useState } from 'react'
import {
  MapPin,
  Utensils,
  Wallet,
  Heart,
  Sparkles,
  LoaderCircle,
  ArrowRight,
  X,
} from 'lucide-react'
import './ProfileSetup.css'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

function ProfileSetup({
  token,
  userId,
  profile = null,
  isEditing = false,
  onComplete,
  onCancel,
}) {
  // Pre-fill the form when editing an existing profile.
  const [city, setCity] = useState(profile?.city || '')

  const [deliveryAddress, setDeliveryAddress] = useState(
    profile?.delivery_address || ''
  )

  const [diet, setDiet] = useState(profile?.diet || '')

  const [allergens, setAllergens] = useState(
    Array.isArray(profile?.allergens)
      ? profile.allergens.join(', ')
      : ''
  )

  const [budget, setBudget] = useState(
    profile?.budget != null ? String(profile.budget) : ''
  )

  const [jainFriendly, setJainFriendly] = useState(
    profile?.jain_friendly == null
      ? ''
      : profile.jain_friendly
        ? 'yes'
        : 'no'
  )

  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function handleSubmit(event) {
    event.preventDefault()

    setError('')
    setLoading(true)

    const updatedProfile = {
      user_id: userId,
      city: city.trim() || null,

      // Save the default delivery address.
      delivery_address: deliveryAddress.trim() || null,

      diet: diet || null,

      allergens: allergens
        .split(',')
        .map((item) => item.trim())
        .filter(Boolean),

      budget: budget === '' ? null : Number(budget),

      jain_friendly:
        jainFriendly === '' ? null : jainFriendly === 'yes',
    }

    try {
      const response = await fetch(`${API_BASE_URL}/profiles`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(updatedProfile),
      })

      const data = await response.json()

      if (!response.ok) {
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : 'Unable to save your profile. Please try again.'
        )
      }

      onComplete(data.profile)
    } catch (err) {
      setError(
        err.message === 'Failed to fetch'
          ? 'Cannot connect to the server. Please check your backend.'
          : err.message
      )
    } finally {
      setLoading(false)
    }
  }

  return (
    <main className="profile-page">
      <section className="profile-layout">

        {/* LEFT: Welcome and introduction */}
        <div className="profile-hero">

          <div className="profile-brand">
            <div className="profile-brand-icon">
              <Utensils size={22} />
            </div>
            <span>Twiggy Genie</span>
          </div>

          <div className="profile-heading">

            <div className="profile-welcome-icon">
              <Sparkles size={25} />
            </div>

            <p className="profile-eyebrow">
              {isEditing
                ? 'UPDATE YOUR EXPERIENCE'
                : 'PERSONALIZE YOUR EXPERIENCE'}
            </p>

            <h1>
              {isEditing ? (
                <>
                  Update your
                  <br />
                  <span>food profile!</span>
                </>
              ) : (
                <>
                  Let's get to know
                  <br />
                  <span>your taste!</span>
                </>
              )}
            </h1>

            <p className="profile-description">
              {isEditing
                ? `Hi, ${userId}! Update your food preferences whenever your tastes change.`
                : `Hi, ${userId}! Tell Twiggy about your food preferences so we can discover meals that suit you.`}
            </p>

          </div>

          <div className="profile-hero-footer">
            <Sparkles size={16} />
            Your food journey, your way.
          </div>

        </div>

        {/* RIGHT: Food preferences form */}
        <div className="profile-form-panel">

          <div className="profile-form-header">
            <p className="profile-form-eyebrow">
              YOUR FOOD PROFILE
            </p>

            <h2>
              {isEditing ? 'Edit preferences' : 'Food preferences'}
            </h2>

            <p>
              A few details will help Twiggy find meals you'll love.
            </p>
          </div>

          <form className="profile-form" onSubmit={handleSubmit}>

            {/* City */}
            <div className="profile-field">
              <label htmlFor="city">
                <MapPin size={17} />
                Which city are you in?
              </label>

              <input
                id="city"
                type="text"
                placeholder="e.g. Hyderabad"
                value={city}
                onChange={(event) => setCity(event.target.value)}
                maxLength={100}
              />
            </div>

            {/* Default delivery address */}
            <div className="profile-field">
              <label htmlFor="deliveryAddress">
                <MapPin size={17} />
                What's your delivery address?
              </label>

              <textarea
                id="deliveryAddress"
                placeholder="Enter your flat number, building, street, area and landmark"
                value={deliveryAddress}
                onChange={(event) =>
                  setDeliveryAddress(event.target.value)
                }
                minLength={5}
                maxLength={500}
                rows={3}
              />

              <span className="profile-hint">
                Twiggy will use this as your default delivery address.
                You can enter a different address during checkout.
              </span>
            </div>

            {/* Food preference */}
            <div className="profile-field">
              <label htmlFor="diet">
                <Utensils size={17} />
                What's your food preference?
              </label>

              <select
                id="diet"
                value={diet}
                onChange={(event) => setDiet(event.target.value)}
              >
                <option value="">Choose your preference</option>
                <option value="veg">Vegetarian</option>
                <option value="nonveg">Non-vegetarian</option>
                <option value="egg">Eggetarian</option>
              </select>
            </div>

            {/* Allergies */}
            <div className="profile-field">
              <label htmlFor="allergens">
                <Heart size={17} />
                Do you have any food allergies?
              </label>

              <input
                id="allergens"
                type="text"
                placeholder="e.g. peanuts, dairy, shellfish"
                value={allergens}
                onChange={(event) => setAllergens(event.target.value)}
              />

              <span className="profile-hint">
                Separate multiple allergies with commas. Leave blank if none.
              </span>
            </div>

            {/* Budget */}
            <div className="profile-field">
              <label htmlFor="budget">
                <Wallet size={17} />
                What's your food budget?
              </label>

              <div className="budget-input">
                <span>₹</span>
                <input
                  id="budget"
                  type="number"
                  min="0"
                  step="1"
                  placeholder="e.g. 500"
                  value={budget}
                  onChange={(event) => setBudget(event.target.value)}
                />
              </div>

              <span className="profile-hint">
                Your approximate budget per order.
              </span>
            </div>

            {/* Jain preference */}
            <div className="profile-field">
              <label htmlFor="jain">
                <Heart size={17} />
                Do you prefer Jain-friendly food?
              </label>

              <select
                id="jain"
                value={jainFriendly}
                onChange={(event) => setJainFriendly(event.target.value)}
              >
                <option value="">No specific preference</option>
                <option value="yes">Yes</option>
                <option value="no">No</option>
              </select>
            </div>

            {error && (
              <div className="profile-error" role="alert">
                {error}
              </div>
            )}

            <button
              type="submit"
              className="profile-submit"
              disabled={loading}
            >
              {loading ? (
                <>
                  <LoaderCircle className="spinner" size={19} />
                  Saving preferences...
                </>
              ) : (
                <>
                  {isEditing ? 'Save Changes' : 'Save my preferences'}
                  <ArrowRight size={19} />
                </>
              )}
            </button>

            {isEditing && (
              <button
                type="button"
                className="profile-submit"
                onClick={onCancel}
                disabled={loading}
                style={{
                  marginTop: '10px',
                  background: 'transparent',
                  color: 'inherit',
                  border: '1px solid currentColor',
                }}
              >
                <X size={18} />
                Cancel
              </button>
            )}

          </form>

          <p className="profile-footer">
            You can update your food preferences later.
          </p>

        </div>

      </section>
    </main>
  )
}

export default ProfileSetup
