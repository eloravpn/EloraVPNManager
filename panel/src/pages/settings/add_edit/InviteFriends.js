import { memo, useEffect, useState } from 'react';
import {
  Alert,
  Box,
  DialogActions,
  FormHelperText,
  Grid,
  IconButton,
  Stack,
  TextField,
  Typography
} from '@mui/material';
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline';
import { Form, Formik, getIn } from 'formik';
import * as yup from 'yup';
import Http from 'components/httpService/Http';
import Button from 'components/button';
import { getReferralSettings, saveReferralSettings } from 'services/referralService';
import { renderInvitePreview, validateLevels } from './inviteFriendsLogic';

const PREVIEW_LINK = 'https://t.me/your_bot?start=123';
const numberError = 'Enter a whole number.';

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
    .min(0, 'Must be 0 to 10000.')
    .max(10000, 'Must be 0 to 10000.')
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
    ),
  share_text: yup.string().trim().required('Enter the share text.'),
  button_label: yup.string().max(64, 'At most 64 characters.').required('Enter a button label.')
});

const toPayload = (values) => ({
  levels: values.levels.map(({ from_count: fromCount, points }) => ({
    from_count: Number(fromCount),
    points: Number(points)
  })),
  friend_bonus: Number(values.friend_bonus),
  order_percent: Number(values.order_percent),
  monthly_cap: Number(values.monthly_cap),
  invite_message: values.invite_message,
  share_text: values.share_text || '',
  button_label: values.button_label
});

const InviteFriends = () => {
  const [initialValues, setInitialValues] = useState(null);
  const [loadError, setLoadError] = useState(null);

  useEffect(() => {
    getReferralSettings()
      .then((data) => setInitialValues(data))
      .catch((err) => {
        setLoadError('Failed to load invite settings.');
        Http.error(err);
      });
  }, []);

  if (loadError) return <Alert severity="error">{loadError}</Alert>;
  if (!initialValues) return <Typography>Loading...</Typography>;

  return (
    <Formik
      initialValues={initialValues}
      validationSchema={validationSchema}
      onSubmit={(values, { setSubmitting }) => {
        saveReferralSettings(toPayload(values))
          .then((res) => Http.success(res))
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
            { from_count: (Number(last?.from_count) || 0) + 1, points: 0 }
          ]);
        };

        const removeLevel = (index) => {
          const next = values.levels.filter((_, i) => i !== index);
          // The first level always starts at 0, so promote the new first row.
          if (index === 0 && next.length) next[0] = { ...next[0], from_count: 0 };
          setFieldValue('levels', next);
        };

        return (
          <Form>
            <Stack spacing={3}>
              <Box>
                <Typography variant="h6" gutterBottom>
                  Reward levels
                </Typography>
                <Typography variant="body2" color="text.secondary" gutterBottom>
                  An inviter earns the points of the highest level they have reached. 1 point equals
                  the toman amount set in CLUB_SCORE_PRICE on the server.
                </Typography>
                <Stack
                  spacing={2}
                  role="group"
                  aria-label="Reward levels"
                  aria-describedby={levelsError ? 'levels-error' : undefined}
                >
                  {values.levels.map((_, index) => (
                    <Grid container spacing={2} alignItems="flex-start" key={index}>
                      <Grid item xs={5}>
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
                      <Grid item xs={5}>
                        <TextField
                          {...fieldProps(`levels[${index}].points`, 'Points paid to the inviter.')}
                          label={`Level ${index + 1}: points`}
                          type="number"
                          inputProps={{ min: 0, max: 10000, step: 1 }}
                        />
                      </Grid>
                      <Grid item xs={2}>
                        <IconButton
                          aria-label={`Remove level ${index + 1}`}
                          disabled={values.levels.length === 1}
                          onClick={() => removeLevel(index)}
                          sx={{ mt: 1 }}
                        >
                          <DeleteOutlineIcon />
                        </IconButton>
                      </Grid>
                    </Grid>
                  ))}
                </Stack>
                {levelsError && (
                  <FormHelperText id="levels-error" role="alert" error sx={{ mt: 1 }}>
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
                {...fieldProps(
                  'friend_bonus',
                  "Points the new friend receives. Paid when the friend's first purchase completes."
                )}
                label="Friend bonus (points)"
                type="number"
                inputProps={{ min: 0, max: 10000, step: 1 }}
              />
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
                multiline
                minRows={4}
              />
              <Box
                role="region"
                aria-label="Invite message preview"
                dir="auto"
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
                <Typography variant="body1">
                  {renderInvitePreview(values.invite_message, {
                    firstName: 'Ali',
                    link: PREVIEW_LINK
                  })}
                </Typography>
              </Box>
              <TextField
                {...fieldProps('share_text', 'Text shown when the inviter shares their link.')}
                label="Share text"
                multiline
                minRows={2}
              />
              <TextField
                {...fieldProps('button_label', 'Label of the share button (max 64 characters).')}
                label="Button label"
                inputProps={{ maxLength: 64 }}
              />
            </Stack>
            <DialogActions>
              <Button type="submit" variant="outlined" isLoading={isSubmitting} color="primary">
                Save
              </Button>
            </DialogActions>
          </Form>
        );
      }}
    </Formik>
  );
};

export default memo(InviteFriends);
