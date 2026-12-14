import { memo, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { UNSAFE_NavigationContext } from 'react-router-dom';
import {
  Alert,
  Box,
  DialogActions,
  FormHelperText,
  Grid,
  IconButton,
  MenuItem,
  Stack,
  TextField,
  Typography
} from '@mui/material';
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline';
import { Form, Formik, getIn, useFormikContext } from 'formik';
import * as yup from 'yup';
import Http from 'components/httpService/Http';
import Button from 'components/button';
import {
  getInviteBotName,
  getReferralSettings,
  saveReferralSettings
} from 'services/referralService';
import { sampleInviteLink } from 'pages/campaigns/invite/inviteFormat';
import {
  renderInvitePreview,
  validateLevels,
  inviteMessageFits,
  shareTextFits,
  shareTextPlacementError,
  renderSharePreview
} from './inviteFriendsLogic';

const numberError = 'Enter a whole number.';

const payOnOptions = [
  <MenuItem key="purchase" value="purchase">
    After first purchase
  </MenuItem>,
  <MenuItem key="join" value="join">
    On joining
  </MenuItem>
];

const validationSchema = yup.object({
  levels: yup.array().test({
    name: 'levels',
    test(value) {
      const message = validateLevels(value);
      return message ? this.createError({ message }) : true;
    }
  }),
  friend_bonus: yup
    .number()
    .typeError(numberError)
    .integer(numberError)
    .min(0, 'Must be 0 to 1000000.')
    .max(1000000, 'Must be 0 to 1000000.')
    .required('Required.'),
  order_percent: yup
    .number()
    .typeError(numberError)
    .integer(numberError)
    .min(0, 'Must be 0 to 100.')
    .max(100, 'Must be 0 to 100.')
    .required('Required.'),
  monthly_cap: yup
    .number()
    .typeError(numberError)
    .integer(numberError)
    .min(0, 'Must be 0 to 100000.')
    .max(100000, 'Must be 0 to 100000.')
    .required('Required.'),
  invite_message: yup
    .string()
    .required('Enter the invite message.')
    .test(
      'has-link',
      'The message must contain {invite_link}.',
      (value) => !!value && value.includes('{invite_link}')
    )
    .test(
      'fits',
      'Too long for one Telegram message. Shorten it (about 4,000 characters fit).',
      (value) => !value || inviteMessageFits(value)
    ),
  share_text: yup
    .string()
    .trim()
    .required('Enter the share text.')
    .test(
      'fits',
      'Too long for the share button. About 300 Persian or 1,900 English characters fit.',
      (value) => !value || shareTextFits(value)
    )
    .test('placement', (value, context) => {
      const message = value ? shareTextPlacementError(value) : null;
      return message ? context.createError({ message }) : true;
    }),
  button_label: yup.string().max(64, 'At most 64 characters.').required('Enter a button label.')
});

const toPayload = (values) => ({
  levels: values.levels.map(({ from_count: fromCount, points, pay_on: payOn }) => ({
    from_count: Number(fromCount),
    points: Number(points),
    pay_on: payOn
  })),
  friend_bonus: Number(values.friend_bonus),
  friend_pay_on: values.friend_pay_on,
  order_percent: Number(values.order_percent),
  monthly_cap: Number(values.monthly_cap),
  invite_message: values.invite_message,
  share_text: values.share_text || '',
  button_label: values.button_label
});

// Save sits far below most fields, so take the user to the first invalid one.
const FocusFirstError = () => {
  const { submitCount, isSubmitting } = useFormikContext();
  const anchor = useRef(null);

  useEffect(() => {
    if (!submitCount || isSubmitting) return;
    const invalid = anchor.current
      .closest('form')
      .querySelector('#levels-error, [aria-invalid="true"]');
    invalid?.focus();
    invalid?.scrollIntoView({ block: 'center' });
  }, [submitCount, isSubmitting]);

  return <span ref={anchor} />;
};

// Reload and in-app links would drop unsaved edits without a word.
// shortcut: the browser's Back button is not covered; needs a data router (useBlocker).
const WarnOnLeave = () => {
  const { dirty } = useFormikContext();
  const { navigator } = useContext(UNSAFE_NavigationContext);

  useEffect(() => {
    if (!dirty) return undefined;
    const warn = (event) => {
      event.preventDefault();
      event.returnValue = '';
    };
    const { push } = navigator;
    navigator.push = (...args) => {
      if (window.confirm('Leave without saving the invite settings?')) push.apply(navigator, args);
    };
    window.addEventListener('beforeunload', warn);
    return () => {
      navigator.push = push;
      window.removeEventListener('beforeunload', warn);
    };
  }, [dirty, navigator]);

  return null;
};

const InviteFriends = () => {
  const [initialValues, setInitialValues] = useState(null);
  const [loadError, setLoadError] = useState(false);
  const [botName, setBotName] = useState('');

  const load = useCallback(() => {
    setLoadError(false);
    getReferralSettings()
      .then((data) => setInitialValues(data))
      .catch((err) => {
        setLoadError(true);
        Http.error(err);
      });
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // only the preview needs it, so a failure must not block editing the settings
  useEffect(() => {
    getInviteBotName()
      .then(setBotName)
      .catch((err) => Http.error(err));
  }, []);

  if (loadError) {
    return (
      <Alert
        severity="error"
        action={
          <Button variant="text" size="small" color="inherit" onClick={load}>
            Retry
          </Button>
        }
      >
        Could not load the invite settings.
      </Alert>
    );
  }
  if (!initialValues) return <Typography>Loading settings…</Typography>;

  return (
    <Formik
      initialValues={initialValues}
      validationSchema={validationSchema}
      onSubmit={(values, { resetForm, setSubmitting }) => {
        saveReferralSettings(toPayload(values))
          .then((res) => {
            Http.success(res);
            resetForm({ values });
          })
          .catch((err) => Http.error(err))
          .finally(() => setSubmitting(false));
      }}
    >
      {({ values, errors, touched, handleChange, handleBlur, setFieldValue, isSubmitting }) => {
        const fieldProps = (name, helper) => {
          const error = getIn(touched, name) && getIn(errors, name);
          return {
            id: name,
            name,
            value: getIn(values, name) ?? '',
            onChange: handleChange,
            onBlur: handleBlur,
            error: Boolean(error),
            helperText: error || helper,
            fullWidth: true
          };
        };
        const levelsError =
          touched.levels && typeof errors.levels === 'string' ? errors.levels : null;

        const addLevel = () => {
          const last = values.levels[values.levels.length - 1];
          setFieldValue('levels', [
            ...values.levels,
            { from_count: (Number(last?.from_count) || 0) + 1, points: 0, pay_on: 'purchase' }
          ]);
        };

        const removeLevel = (index) => {
          const next = values.levels.filter((_, i) => i !== index);
          // The first level always starts at 0, so promote the new first row.
          if (index === 0 && next.length) next[0] = { ...next[0], from_count: 0 };
          setFieldValue('levels', next);
          // The pressed button goes away, so hand focus to the neighbouring level.
          document.getElementById(`levels[${Math.min(index, next.length - 1)}].points`)?.focus();
        };

        return (
          <Form>
            <Stack spacing={3}>
              <Box>
                <Typography variant="h6" component="h2" gutterBottom>
                  Reward levels
                </Typography>
                <Typography variant="body2" color="text.secondary" gutterBottom>
                  An inviter earns the points of the highest level they have reached. Each point is
                  worth a fixed toman amount set on the server. “On joining” pays once the friend is
                  in your channel (or has opened the bot, if no channel is set), within the next
                  scheduled run.
                </Typography>
                <Box
                  display="flex"
                  flexDirection="column"
                  gap={{ xs: 4, sm: 2 }}
                  mt={3}
                  role="group"
                  aria-label="Reward levels"
                  aria-describedby={levelsError ? 'levels-error' : undefined}
                >
                  {values.levels.map((_, index) => (
                    <Grid container spacing={2} alignItems="flex-start" key={index}>
                      <Grid item xs={12} sm={4}>
                        <TextField
                          {...fieldProps(
                            `levels[${index}].from_count`,
                            index === 0
                              ? 'The first level always starts at 0.'
                              : 'Applies once the inviter already has this many rewarded friends.'
                          )}
                          label={`Level ${index + 1}: already-rewarded friends needed`}
                          type="number"
                          disabled={index === 0}
                          inputProps={{ min: 0, step: 1 }}
                        />
                      </Grid>
                      <Grid item xs={12} sm={3}>
                        <TextField
                          {...fieldProps(`levels[${index}].points`, 'Points paid to the inviter.')}
                          label={`Level ${index + 1}: points`}
                          type="number"
                          inputProps={{ min: 0, max: 1000000, step: 1 }}
                        />
                      </Grid>
                      <Grid item xs sm={4}>
                        <TextField
                          {...fieldProps(`levels[${index}].pay_on`, 'When the inviter is paid.')}
                          label={`Level ${index + 1}: pay`}
                          select
                        >
                          {payOnOptions}
                        </TextField>
                      </Grid>
                      <Grid item xs="auto">
                        <IconButton
                          aria-label={`Remove level ${index + 1}`}
                          disabled={values.levels.length === 1}
                          onClick={() => removeLevel(index)}
                          sx={{ mt: 0.75, width: 44, height: 44 }}
                        >
                          <DeleteOutlineIcon />
                        </IconButton>
                      </Grid>
                    </Grid>
                  ))}
                </Box>
                {levelsError && (
                  <FormHelperText id="levels-error" role="alert" tabIndex={-1} error sx={{ mt: 1 }}>
                    {levelsError}
                  </FormHelperText>
                )}
                <Box sx={{ mt: 1 }}>
                  <Button variant="outlined" onClick={addLevel}>
                    Add level
                  </Button>
                </Box>
              </Box>

              <TextField
                {...fieldProps('friend_bonus', 'Points the new friend receives.')}
                label="Friend bonus (points)"
                type="number"
                inputProps={{ min: 0, max: 1000000, step: 1 }}
              />
              <TextField
                {...fieldProps('friend_pay_on', 'When the new friend is paid.')}
                label="Friend bonus: pay"
                select
              >
                {payOnOptions}
              </TextField>
              <TextField
                {...fieldProps(
                  'order_percent',
                  'Percent of every completed order by an invited friend paid to the inviter as points, in addition to the level reward (0 to 100).'
                )}
                label="Order percent (%)"
                type="number"
                inputProps={{ min: 0, max: 100, step: 1 }}
              />
              <TextField
                {...fieldProps(
                  'monthly_cap',
                  'Most rewarded invites one inviter can earn per month. 0 = unlimited.'
                )}
                label="Monthly cap (rewarded invites per inviter)"
                type="number"
                inputProps={{ min: 0, max: 100000, step: 1 }}
              />
              <TextField
                {...fieldProps(
                  'invite_message',
                  "Must contain {invite_link}. Macros: {first_name} is the friend's first name, {invite_link} is their personal link."
                )}
                label="Invite message"
                inputProps={{ dir: 'auto' }}
                multiline
                minRows={4}
              />
              <Box
                role="region"
                aria-label="Invite message preview"
                sx={{
                  border: 1,
                  borderColor: 'divider',
                  borderRadius: 2,
                  p: 2,
                  whiteSpace: 'pre-wrap'
                }}
              >
                <Typography variant="caption" color="text.secondary" display="block" gutterBottom>
                  Preview (sample friend "Ali")
                </Typography>
                <Typography variant="body1" dir="auto">
                  {renderInvitePreview(values.invite_message, {
                    firstName: 'Ali',
                    link: sampleInviteLink(botName)
                  })}
                </Typography>
              </Box>
              <TextField
                {...fieldProps(
                  'share_text',
                  'Sent by your customer to friends. Use {invite_link} to choose where the link goes; without it the link comes first.'
                )}
                label="Share text"
                inputProps={{ dir: 'auto' }}
                multiline
                minRows={2}
              />
              <Box
                role="region"
                aria-label="Share text preview"
                sx={{
                  border: 1,
                  borderColor: 'divider',
                  borderRadius: 2,
                  p: 2,
                  whiteSpace: 'pre-wrap'
                }}
              >
                <Typography variant="caption" color="text.secondary" display="block" gutterBottom>
                  What the friend receives
                </Typography>
                <Typography variant="body1" dir="auto">
                  {renderSharePreview(values.share_text ?? '', sampleInviteLink(botName))}
                </Typography>
              </Box>
              <TextField
                {...fieldProps('button_label', 'Label of the share button (max 64 characters).')}
                label="Button label"
                inputProps={{ maxLength: 64, dir: 'auto' }}
              />
            </Stack>
            <DialogActions>
              <Button type="submit" variant="outlined" isLoading={isSubmitting} color="primary">
                Save
              </Button>
            </DialogActions>
            <FocusFirstError />
            <WarnOnLeave />
          </Form>
        );
      }}
    </Formik>
  );
};

export default memo(InviteFriends);
